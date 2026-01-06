#!/usr/bin/env Rscript
# =====================================================
# Step 03: Static MST Backbone Network (2009-2024)
# Extract top 60 edges from Maximum Spanning Tree
# Based on original implementation from 03-static-MST-静态.ipynb
# =====================================================

# Load required packages
library(igraph)
library(dplyr)
library(ggplot2)
library(ggrepel)

# Load common functions
if (!file.exists("common_functions.R")) {
  stop("Error: common_functions.R not found in current directory")
}
source("common_functions.R")

# ===================== Configuration =====================

TOP_K_EDGES <- 60   # Number of edges to select from MST backbone

cat(strrep("=", 80), "\n")
cat("Step 03: Static MST Backbone Network (2009-2024)\n")
cat(strrep("=", 80), "\n\n")

# Setup
output_dir <- create_output_directory("03_static_mst_top60edges")
write_csv_utf8_bom <- create_csv_writer(output_dir)

# ===================== MST Backbone Function =====================

mst_backbone <- function(graph) {
  if (ecount(graph) == 0) {
    return(graph)
  }
  w <- E(graph)$weight
  if (is.null(w)) stop("Graph must have 'weight' attribute.")
  # Use negative weight to get "maximum" spanning tree
  mst(graph, weights = -w)
}

# ===================== Build Full Network =====================

cat("Loading network data...\n")
df_joined <- load_network_data()

# Filter for full time range 2009-2024
df_joined <- df_joined %>%
  filter(year >= 2009, year <= 2024)

cat("Total records (2009-2024):", nrow(df_joined), "\n")

# Aggregate within papers
df_unique <- df_joined %>%
  group_by(pmcid, AA_institution, COI_company) %>%
  summarise(weight_paper = sum(weight, na.rm = TRUE), .groups = "drop")

# Create edge list across papers
edge_list <- df_unique %>%
  group_by(AA_institution, COI_company) %>%
  summarise(
    weight = sum(weight_paper, na.rm = TRUE),
    pmcid_count = n_distinct(pmcid),
    .groups = "drop"
  )

cat("Total edge list:", nrow(edge_list), "\n")

# Build undirected graph
edge_list_for_graph <- edge_list %>%
  rename(from_org = AA_institution, to_org = COI_company)

g_full <- graph_from_data_frame(
  edge_list_for_graph %>% select(from_org, to_org, weight),
  directed = FALSE
)
E(g_full)$weight <- edge_list_for_graph$weight

cat("Full network: nodes =", vcount(g_full), " edges =", ecount(g_full), "\n")

# Extract largest connected component
comps <- components(g_full)
main_id <- which.max(comps$csize)
main_nodes <- which(comps$membership == main_id)
g_main <- induced_subgraph(g_full, vids = main_nodes)

cat("Largest connected component: nodes =", vcount(g_main),
    " edges =", ecount(g_main), "\n")

# Extract MST backbone
cat("\nExtracting MST backbone...\n")
g_mst <- mst_backbone(g_main)

cat("MST backbone: nodes =", vcount(g_mst), " edges =", ecount(g_mst), "\n")

# ===================== Calculate Organization Statistics =====================

cat("\nCalculating organization statistics...\n")
organization_stats <- calculate_org_stats(df_unique)

# ===================== Select Top 60 Edges =====================

# Get MST edge table
edge_df_mst <- igraph::as_data_frame(g_mst, what = "edges")
edge_df_mst <- as.data.frame(edge_df_mst, stringsAsFactors = FALSE)
colnames(edge_df_mst)[1:3] <- c("from", "to", "weight")

# Sort by weight descending and select top edges
edge_df_mst_sorted <- edge_df_mst %>%
  arrange(desc(weight))

top_edges <- edge_df_mst_sorted %>%
  slice_head(n = TOP_K_EDGES)

cat("\n✓ Selected Top", TOP_K_EDGES, "edges (by weight descending)\n")
cat("  Weight range: [", min(top_edges$weight), ",", max(top_edges$weight), "]\n")

# Save top edges
top_edges_out <- top_edges %>%
  rename(AA_institution = from, COI_company = to)

write_csv_utf8_bom(top_edges_out, "mst_top60_edges.csv")
cat("✓ Top edges saved\n")

# ===================== Build Subgraph with Top Edges =====================

# Get all nodes from top edges
nodes_in_top_edges <- unique(c(top_edges$from, top_edges$to))

# Build subgraph with only top edges
g_sub <- graph_from_data_frame(
  top_edges %>% select(from, to, weight),
  directed = FALSE
)
E(g_sub)$weight <- top_edges$weight

nodes_mst_sub <- vcount(g_sub)
edges_mst_sub <- ecount(g_sub)

cat("Subgraph (top edges): nodes =", nodes_mst_sub,
    " edges =", edges_mst_sub, "\n")

# ===================== Calculate Node Positions =====================

cat("\nCalculating node positions for visualization...\n")

# Filter organization stats for nodes in subgraph
organization_stats_sub <- organization_stats %>%
  filter(organization %in% nodes_in_top_edges)

# Calculate x position (AA gradient)
organization_stats_sub <- organization_stats_sub %>%
  mutate(
    x = case_when(
      type == "COI_only" ~ 1,
      type == "AA_only" ~ 100,
      type == "Shared" ~ 1 + 99 * (aa_count / pmax(aa_count + coi_count, 1)),
      TRUE ~ 50
    )
  )

# Calculate y position (ranked within each type)
organization_stats_sub <- organization_stats_sub %>%
  group_by(type) %>%
  mutate(y = seq(1, 100, length.out = n())) %>%
  ungroup()

node_positions <- organization_stats_sub %>%
  select(organization, x, y, type, total_count)

# ===================== Prepare Edge Data for Visualization =====================

valid_edges <- top_edges %>%
  left_join(node_positions, by = c("from" = "organization")) %>%
  rename(from_x = x, from_y = y) %>%
  left_join(node_positions, by = c("to" = "organization")) %>%
  rename(to_x = x, to_y = y)

# ===================== Create River Plot =====================

cat("\nCreating MST backbone visualization...\n")

p_river <- ggplot() +
  geom_curve(
    data = valid_edges,
    aes(x = from_x, xend = to_x,
        y = from_y, yend = to_y),
    linewidth = 0.5,
    curvature = 0.2,
    color = "gray70",
    alpha = 0.5
  ) +
  geom_point(
    data = node_positions,
    aes(x = x, y = y, color = type, size = total_count),
    alpha = 0.8
  ) +
  geom_text_repel(
    data = node_positions,
    aes(x = x, y = y, label = organization, color = type),
    size = 6,
    max.overlaps = 50,
    segment.size = 0.2,
    min.segment.length = 0.1
  ) +
  scale_color_manual(
    values = c(
      "COI_only" = "#1f77b4",
      "Shared" = "#2ca02c",
      "AA_only" = "#d62728",
      "Other" = "grey50"
    )
  ) +
  scale_size_continuous(
    name = "Number of articles / Edge weight",
    range = c(1, 10)
  ) +
  labs(
    x = "COI-company–AA-institution MST backbone (2009-2024, Top-60 edges by weight)",
    y = " "
  ) +
  theme_minimal() +
  theme(
    legend.position = "bottom",
    plot.title = element_text(hjust = 0.5, size = 16, face = "bold"),
    plot.subtitle = element_text(hjust = 0.5, size = 16),
    axis.text.y = element_blank(),
    axis.ticks.y = element_blank(),
    panel.grid.major.y = element_blank(),
    panel.grid.minor.y = element_blank()
  ) +
  annotate("text", x = 1, y = 105, label = "COI_only", size = 6,
           color = "#1f77b4", fontface = "bold") +
  annotate("text", x = 50, y = 105, label = "Both", size = 6,
           color = "#2ca02c", fontface = "bold") +
  annotate("text", x = 100, y = 105, label = "AA_only", size = 6,
           color = "#d62728", fontface = "bold") +
  annotate("segment", x = 1, xend = 100, y = 102, yend = 102,
           color = "gray50", size = 0.5, linetype = "dashed") +
  annotate("text", x = 1, y = 103, label = "0% AA", size = 6, color = "gray30") +
  annotate("text", x = 25, y = 103, label = "25% AA", size = 6, color = "gray30") +
  annotate("text", x = 50, y = 103, label = "50% AA", size = 6, color = "gray30") +
  annotate("text", x = 75, y = 103, label = "75% AA", size = 6, color = "gray30") +
  annotate("text", x = 100, y = 103, label = "100% AA", size = 6, color = "gray30")

# Save plot
png_name <- "mst_backbone_top60edges.png"
ggsave(
  file.path(output_dir, png_name),
  plot = p_river,
  width = 16,
  height = 12,
  dpi = 60
)

cat("✓ MST river plot saved:", png_name, "\n")

# ===================== Save Node Table =====================

nodes_out <- node_positions %>%
  left_join(
    organization_stats %>% select(organization, aa_count, coi_count, total_count),
    by = c("organization" = "organization")
  )

write_csv_utf8_bom(nodes_out, "mst_top60_nodes.csv")
cat("✓ Node table saved\n")

# ===================== Save Summary Statistics =====================

summary_df <- data.frame(
  period = "2009-2024 (Top-60-edges)",
  year_from = 2009,
  year_to = 2024,
  records_all = nrow(df_joined),
  nodes_full_all = vcount(g_full),
  edges_full_all = ecount(g_full),
  nodes_main_all = vcount(g_main),
  edges_main_all = ecount(g_main),
  nodes_mst_all = vcount(g_mst),
  edges_mst_all = ecount(g_mst),
  nodes_mst_top = nodes_mst_sub,
  edges_mst_top = edges_mst_sub,
  top_edges_selected = TOP_K_EDGES,
  stringsAsFactors = FALSE
)

write_csv_utf8_bom(summary_df, "mst_summary_statistics.csv")

cat("\n", strrep("=", 80), "\n")
cat("✅ Static MST Network Construction Complete (Top 60 edges strategy)!\n")
cat(strrep("=", 80), "\n\n")

cat("Summary statistics:\n")
print(summary_df)

cat("\nAll output files saved to:", output_dir, "\n\n")

cat("Generated files:\n")
cat("  - mst_top60_edges.csv: Top 60 edges by weight\n")
cat("  - mst_top60_nodes.csv: Node statistics\n")
cat("  - mst_backbone_top60edges.png: MST visualization\n")
cat("  - mst_summary_statistics.csv: Network summary\n")

