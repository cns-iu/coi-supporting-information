#!/usr/bin/env Rscript

# —— Static MST Backbone Network: 2009-2024 Full Period (Top 60 Edges Strategy)——

# —— Check and install required packages ——
if (!require("ggnewscale", quietly = TRUE)) {
  cat("Installing ggnewscale package...\n")
  install.packages("ggnewscale", repos = "https://cloud.r-project.org/")
}

# —— Load required packages ——
library(igraph)
library(dplyr)
library(ggplot2)
library(ggrepel)
library(ggnewscale)  # For multiple color mappings in the same plot

# =========================
# 0. Create output directory (timestamped)
# =========================

# Get current timestamp
timestamp <- format(Sys.time(), "%Y%m%d_%H%M%S")
output_dir <- sprintf("output_static_MST_top60edges_2009_2024_%s", timestamp)

# Create output directory
if (!dir.exists(output_dir)) {
  dir.create(output_dir, recursive = TRUE)
  cat("✓ Created output directory:", output_dir, "\n")
} else {
  cat("✓ Output directory exists:", output_dir, "\n")
}

# =========================
# 0.5 Helper: Write UTF-8-BOM CSV (with output directory)
# =========================
write_csv_utf8_bom <- function(df, filename) {
  # Automatically add output directory prefix
  full_path <- file.path(output_dir, filename)
  con <- file(full_path, open = "wb")   # Binary write to avoid blank first line
  on.exit(close(con), add = TRUE)
  # Write BOM
  writeBin(charToRaw("\ufeff"), con)
  # Write header and content
  write.table(
    df,
    con,
    sep       = ",",
    row.names = FALSE,
    col.names = TRUE,
    qmethod   = "double"
  )
}

# =========================
# 1. Load data: network + pmcid year mapping
# =========================

# ✅ Pipeline data file paths
network_file <- "data/network.csv"
mapping_file <- "data/pmcid_year.csv"

df_raw <- read.csv(network_file, stringsAsFactors = FALSE, check.names = FALSE)

# Check required columns
required_cols <- c("pmcid", "institution", "O-NORM_new", "weight")
missing_cols <- setdiff(required_cols, colnames(df_raw))
if (length(missing_cols) > 0) {
  stop(paste("Input file missing columns:", paste(missing_cols, collapse = ", ")))
}

# Read pmcid-year mapping
map_raw <- read.csv(mapping_file, stringsAsFactors = FALSE, check.names = FALSE)

# Assume mapping table has columns pmcid, year; convert to character for inner_join
df_joined <- df_raw %>%
  mutate(pmcid = as.character(pmcid)) %>%
  inner_join(
    map_raw %>% mutate(pmcid = as.character(pmcid)),
    by = "pmcid"
  )

# Convert year to integer, remove missing year
df_joined <- df_joined %>%
  mutate(year = suppressWarnings(as.integer(year))) %>%
  filter(!is.na(year))

# Filter 2009-2024 data
df_joined <- df_joined %>%
  filter(year >= 2009, year <= 2024)

cat("Total records (2009-2024):", nrow(df_joined), "\n")

# Rename columns
df_joined <- df_joined %>%
  rename(
    AA_institution = institution,
    COI_company    = `O-NORM_new`
  ) %>%
  filter(
    !is.na(AA_institution), AA_institution != "",
    !is.na(COI_company),    COI_company    != ""
  )

cat("Valid records (after filtering):", nrow(df_joined), "\n")

# =========================
# 2. Top K configuration
# =========================

TOP_K_EDGES <- 60   # Number of edges to select in backbone network

# =========================
# 3. Maximum spanning tree function
# =========================
mst_backbone <- function(graph) {
  if (ecount(graph) == 0) {
    return(graph)  # Return empty graph as is
  }
  w <- E(graph)$weight
  if (is.null(w)) stop("Graph must have 'weight' attribute.")
  # Use negative weights to get maximum spanning tree
  mst(graph, weights = -w)
}

# =========================
# 4. Build full period network
# =========================

cat("\n==============================\n")
cat("Building Static MST Network: 2009-2024 Full Period (Top 60 Edges Strategy)\n")
cat("==============================\n")

# Within each paper: sum weights for each institution-company pair
df_unique <- df_joined %>%
  group_by(pmcid, AA_institution, COI_company) %>%
  summarise(
    weight_paper = sum(weight, na.rm = TRUE),
    .groups      = "drop"
  )

# Aggregate across papers: edge list
edge_list <- df_unique %>%
  group_by(AA_institution, COI_company) %>%
  summarise(
    weight      = sum(weight_paper, na.rm = TRUE),   # Edge weight
    pmcid_count = n_distinct(pmcid),                 # Number of papers containing this edge
    .groups     = "drop"
  )

cat("Total edge list:", nrow(edge_list), "\n")

# Build undirected graph
edge_list_for_graph <- edge_list %>%
  rename(
    from_org = AA_institution,
    to_org   = COI_company
  )

g_full <- graph_from_data_frame(
  edge_list_for_graph %>% select(from_org, to_org, weight),
  directed = FALSE
)
E(g_full)$weight <- edge_list_for_graph$weight

cat("Full network: nodes =", vcount(g_full),
    " edges =", ecount(g_full), "\n")

# Main component
comps <- components(g_full)
main_id <- which.max(comps$csize)
main_nodes <- which(comps$membership == main_id)
g_main <- induced_subgraph(g_full, vids = main_nodes)

cat("Main component: nodes =", vcount(g_main),
    " edges =", ecount(g_main), "\n")

# Extract MST backbone
g_mst <- mst_backbone(g_main)

cat("MST backbone: nodes =", vcount(g_mst),
    " edges =", ecount(g_mst), "\n")

# =========================
# 5. Calculate node statistics
# =========================

inst_pmcid <- df_unique %>%
  transmute(organization = AA_institution, pmcid) %>%
  distinct()

comp_pmcid <- df_unique %>%
  transmute(organization = COI_company, pmcid) %>%
  distinct()

org_total <- bind_rows(inst_pmcid, comp_pmcid) %>%
  distinct() %>%
  group_by(organization) %>%
  summarise(
    total_count = n_distinct(pmcid),
    .groups     = "drop"
  )

aa_counts <- df_unique %>%
  group_by(AA_institution) %>%
  summarise(
    aa_count = n_distinct(pmcid),
    .groups  = "drop"
  ) %>%
  rename(organization = AA_institution)

coi_counts <- df_unique %>%
  group_by(COI_company) %>%
  summarise(
    coi_count = n_distinct(pmcid),
    .groups   = "drop"
  ) %>%
  rename(organization = COI_company)

organization_stats <- org_total %>%
  left_join(aa_counts,  by = "organization") %>%
  left_join(coi_counts, by = "organization") %>%
  mutate(
    aa_count  = ifelse(is.na(aa_count),  0L, aa_count),
    coi_count = ifelse(is.na(coi_count), 0L, coi_count),
    type = case_when(
      aa_count > 0 & coi_count == 0 ~ "AA_only",
      aa_count == 0 & coi_count > 0 ~ "COI_only",
      aa_count > 0 & coi_count > 0  ~ "Shared",
      TRUE                           ~ "Other"
    )
  )

# =========================
# 6. Select Top 60 edges from MST (fix from/to direction)
# =========================

# Get MST edge table
edge_df_mst <- igraph::as_data_frame(g_mst, what = "edges")
edge_df_mst <- as.data.frame(edge_df_mst, stringsAsFactors = FALSE)
colnames(edge_df_mst)[1:3] <- c("from", "to", "weight")

# Sort by weight descending, select Top 60 edges
edge_df_mst_sorted <- edge_df_mst %>%
  arrange(desc(weight))

top_edges_raw <- edge_df_mst_sorted %>%
  slice_head(n = TOP_K_EDGES)

cat("\n✓ Selected Top", TOP_K_EDGES, "edges (by weight descending)\n")
cat("  Weight range: [", min(top_edges_raw$weight), ",", max(top_edges_raw$weight), "]\n")

# ⚠️ Key fix: look up original edge_list to determine correct AA/COI direction
# Undirected graph as_data_frame() may not preserve original from/to order
# Need to match original edge_list to determine which is AA_institution vs COI_company

cat("\n⚙️ Fixing edge direction (looking up original edge_list)...\n")

# Create lookup key for original edges (AA->COI direction)
edge_list_keys <- paste(edge_list$AA_institution, edge_list$COI_company, sep = "|||")

# Fix top_edges direction
top_edges <- top_edges_raw %>%
  mutate(
    # Create two possible keys
    key_as_is    = paste(from, to, sep = "|||"),
    key_reversed = paste(to, from, sep = "|||"),
    # Check which order matches original edge_list
    is_original_order = key_as_is %in% edge_list_keys,
    # Determine correct AA and COI based on match result
    AA_institution = if_else(is_original_order, from, to),
    COI_company    = if_else(is_original_order, to, from)
  )

# Count direction fixes
n_original <- sum(top_edges$is_original_order)
n_reversed <- sum(!top_edges$is_original_order)
cat("  - Original order correct:", n_original, "edges\n")
cat("  - Order corrected:", n_reversed, "edges\n")

# Clean intermediate columns, keep necessary fields
top_edges <- top_edges %>%
  select(from, to, weight, AA_institution, COI_company)

# Output Top 60 edge table (using corrected AA/COI columns)
top_edges_out <- top_edges %>%
  select(AA_institution, COI_company, weight)

edge_out_name <- "static_MST_top60_edges_2009_2024.csv"
write_csv_utf8_bom(top_edges_out, edge_out_name)
cat("✓ Top 60 edge table saved:", file.path(output_dir, edge_out_name), "\n")
cat("  (AA_institution/COI_company direction fixed)\n")

# =========================
# 7. Extract involved nodes and build subgraph
# =========================

# Extract all nodes involved in Top 60 edges
nodes_keep <- unique(c(top_edges$from, top_edges$to))

cat("✓ Top 60 edges involve nodes:", length(nodes_keep), "\n")

# Build subgraph (containing these edges)
g_mst_sub <- graph_from_data_frame(
  top_edges %>% select(from, to, weight),
  directed = FALSE
)

nodes_mst_sub <- vcount(g_mst_sub)
edges_mst_sub <- ecount(g_mst_sub)

cat("Sub-backbone network: nodes =", nodes_mst_sub,
    " edges =", edges_mst_sub, "\n")

# Count node type distribution
nodes_stats <- organization_stats %>%
  filter(organization %in% nodes_keep) %>%
  count(type) %>%
  arrange(desc(n))

cat("\nNode type distribution:\n")
print(nodes_stats)

# =========================
# 8. Calculate layout coordinates (river plot style)
# =========================

organization_stats_sub <- organization_stats %>%
  filter(organization %in% nodes_keep) %>%
  mutate(
    x = case_when(
      type == "COI_only" ~ 1,
      type == "AA_only"  ~ 100,
      type == "Shared"   ~ 1 + 99 * (aa_count / pmax(aa_count + coi_count, 1)),
      TRUE               ~ 50
    ),
    # Dynamic label size: adjust based on organization name length
    label_size = case_when(
      nchar(organization) > 80 ~ 28,  # Longest names use small font
      nchar(organization) > 60 ~ 35,  # Medium length
      TRUE ~ 45                        # Short names use large font
    )
  ) %>%
  group_by(type) %>%
  mutate(
    y = seq(1, 100, length.out = n())  # Leave 5% margin, increase node spacing
  ) %>%
  ungroup()

node_positions <- organization_stats_sub %>%
  select(organization, x, y, type, total_count, label_size)

# =========================
# 9. Prepare edge data for plotting
# =========================

valid_edges <- top_edges %>%
  left_join(
    node_positions,
    by = c("from" = "organization")
  ) %>%
  rename(from_x = x, from_y = y) %>%
  left_join(
    node_positions,
    by = c("to" = "organization")
  ) %>%
  rename(to_x = x, to_y = y)

# =========================
# 10. Draw river-style backbone network
# =========================

# Weight visualization configuration
USE_COLOR_GRADIENT <- TRUE    # Whether to use color gradient for weight
USE_SQRT_TRANSFORM <- TRUE    # Whether to use sqrt transform (enhance low weight edge visibility)
EDGE_SIZE_RANGE <- c(0.5, 4.5)  # Edge thickness range (larger range = higher discrimination)

cat("✓ Edge weight visualization settings:\n")
cat("  - Weight range: [", min(valid_edges$weight), ",", max(valid_edges$weight), "]\n")
cat("  - Edge thickness range:", EDGE_SIZE_RANGE[1], "-", EDGE_SIZE_RANGE[2], "\n")
cat("  - Color gradient:", ifelse(USE_COLOR_GRADIENT, "enabled", "disabled"), "\n")
cat("  - Sqrt transform:", ifelse(USE_SQRT_TRANSFORM, "enabled", "disabled"), "\n")

# Prepare weight transform (optional)
valid_edges <- valid_edges %>%
  mutate(
    weight_display = if(USE_SQRT_TRANSFORM) sqrt(weight) else weight
  )

p_river <- ggplot() +
  # Edges: use color gradient
  geom_curve(
    data = valid_edges,
    aes(x = from_x, xend = to_x,
        y = from_y, yend = to_y,
        size = weight_display,      # Edge thickness represents weight
        color = weight,             # Edge color represents weight (continuous variable)
        alpha = weight),            # Edge alpha also represents weight
    curvature = 0.2
  ) +
  scale_size_continuous(
    name = "Edge thickness",
    range = EDGE_SIZE_RANGE,
    guide = "none"                  # Hide thickness legend, keep color legend
  ) +
  scale_color_gradient(
    name = "Edge weight",
    low = "gray80",
    high = "navy",
    guide = guide_colorbar(
      order = 3,
      barwidth = 15,
      barheight = 2,
      label.position = "bottom",
      title.position = "top",
      title.hjust = 0.5,
      label.hjust = 0.5,
      frame.colour = "black",
      ticks.colour = "black",
      title.theme = element_text(size = 40),
      label.theme = element_text(size = 25)
    )
  ) +
  scale_alpha_continuous(
    range = c(0.6, 1.0),
    guide = "none"  # Hide alpha legend
  ) +
  ggnewscale::new_scale_color() +  # Reset color mapping for nodes
  ggnewscale::new_scale("size") +  # Reset size mapping for nodes
  geom_point(
    data = node_positions,
    aes(x = x, y = y, fill = type, size = total_count),  # Restore node size mapping
    shape = 21,  # Use fillable circles
    color = "white",  # White border
    stroke = 0.5,
    alpha = 0.8
  ) +
  scale_fill_manual(
    name = "Node type",
    breaks = c("COI_only", "Shared", "AA_only"),  # legend in the left-to-right order of the figure (2026-12-18)
    values = c(
      "COI_only" = "#1f77b4",
      "Shared"   = "#2ca02c",
      "AA_only"  = "#d62728",
      "Other"    = "grey50"
    ),
    guide = guide_legend(
      order = 1,
      title.position = "top",
      title.hjust = 0.5,
      override.aes = list(size = 18, shape = 21, color = "white", stroke = 0.5)
    )
  ) +
  scale_size_continuous(
    name = "Number of publications",
    range = c(10, 30),              # Node size range
    breaks = scales::pretty_breaks(n = 5),
    guide = guide_legend(
      order = 2,
      title.position = "top",
      title.hjust = 0.5,
      override.aes = list(shape = 21, fill = "gray60", color = "white", stroke = 0.5)
    )
  ) +
  geom_text_repel(
    data = node_positions,
    aes(x = x, y = y, label = organization, color = type),  # Label color by type
    size = node_positions$label_size / .pt,  # Dynamic size: longer names use smaller font
    max.overlaps = 50,
    segment.size = 0.2,
    min.segment.length = 0.1
  ) +
  scale_color_manual(
    values = c(
      "COI_only" = "#1f77b4",
      "Shared"   = "#2ca02c",
      "AA_only"  = "#d62728",
      "Other"    = "grey50"
    ),
    guide = "none"  # Hide color legend (already have fill legend)
  ) +
  labs(
    x = "COI-company-AA–institution linkage network (2009-2024)",
    y = " "
  ) +
  theme_minimal(base_size = 40) +  # Set base font size to 30pt
  theme(
    legend.position      = "bottom",  # Legend at bottom
    legend.box           = "horizontal",  # Legend horizontal layout
    legend.box.just      = "left",  # Legend aligned left
    legend.spacing.x     = unit(1.5, "cm"), # Horizontal spacing between legends
    legend.text          = element_text(size = 40),
    legend.title         = element_text(size = 40),
    legend.margin        = margin(t = 10, b = 5),  # Legend vertical margin
    plot.title           = element_text(hjust = 0.5, size = 50, face = "bold"),
    plot.subtitle        = element_text(hjust = 0.5, size = 50),
    axis.title.x         = element_text(size = 50),
    axis.title.y         = element_text(size = 50),
    axis.text.x          = element_text(size = 50),
    axis.text.y          = element_blank(),
    axis.ticks.y         = element_blank(),
    panel.grid.major.y   = element_blank(),
    panel.grid.minor.y   = element_blank()
  ) +
  annotate("text", x = 1,   y = 105, label = "COI_only",  size = 45 / .pt,
           color = "#1f77b4", fontface = "bold") +
  annotate("text", x = 50,  y = 105, label = "Shared",      size = 45 / .pt,
           color = "#2ca02c", fontface = "bold") +
  annotate("text", x = 100, y = 105, label = "AA_only",   size = 45 / .pt,
           color = "#d62728", fontface = "bold") +
  annotate("segment", x = 1,   xend = 100, y = 102, yend = 102,
           color = "gray50", size = 0.5, linetype = "dashed") +
  annotate("text", x = 1,   y = 103, label = "0% AA",   size = 36 / .pt, color = "gray30") +
  annotate("text", x = 25,  y = 103, label = "25% AA",  size = 36 / .pt, color = "gray30") +
  annotate("text", x = 50,  y = 103, label = "50% AA",  size = 36 / .pt, color = "gray30") +
  annotate("text", x = 75,  y = 103, label = "75% AA",  size = 36 / .pt, color = "gray30") +
  annotate("text", x = 100, y = 103, label = "100% AA", size = 36 / .pt, color = "gray30") +
  coord_cartesian(ylim = c(-2, 106), clip = "off")  # Control y-axis range, reduce top margin

# Save PNG format (high resolution)
png_name <- "static_MST_top60edges_2009_2024.png"
ggsave(
  file.path(output_dir, png_name),
  plot   = p_river,
  width  = 30,
  height = 36,
  dpi    = 300
)
cat("✓ MST river plot (PNG) saved:", file.path(output_dir, png_name), "\n")

# Save PDF format (vector, can be opened in Photoshop and saved as PSD)
pdf_name <- "static_MST_top60edges_2009_2024.pdf"
ggsave(
  file.path(output_dir, pdf_name),
  plot   = p_river,
  width  = 30,
  height = 36,              # Increased height to accommodate full legend
  device = cairo_pdf        # cairo_pdf handles font embedding automatically
)
cat("✓ MST river plot (PDF vector) saved:", file.path(output_dir, pdf_name), "\n")
cat("  Tip: PDF can be opened in Adobe Photoshop and saved as PSD\n")
cat("  PDF height increased to 28 inches to ensure complete legend display\n")

# =========================
# 11. Output node table
# =========================

nodes_out <- node_positions %>%
  left_join(
    organization_stats %>% select(organization, aa_count, coi_count, total_count),
    by = c("organization" = "organization")
  )

nodes_out_name <- "static_MST_top60edges_nodes_2009_2024.csv"
write_csv_utf8_bom(nodes_out, nodes_out_name)
cat("✓ Node table saved:", file.path(output_dir, nodes_out_name), "\n")

# =========================
# 12. Output summary statistics
# =========================

summary_df <- data.frame(
  period          = "2009-2024 (Top-60-edges)",
  year_from       = 2009,
  year_to         = 2024,
  records_all     = nrow(df_joined),
  nodes_full_all  = vcount(g_full),
  edges_full_all  = ecount(g_full),
  nodes_main_all  = vcount(g_main),
  edges_main_all  = ecount(g_main),
  nodes_mst_all   = vcount(g_mst),
  edges_mst_all   = ecount(g_mst),
  nodes_mst_top   = nodes_mst_sub,
  edges_mst_top   = edges_mst_sub,
  top_edges_selected = TOP_K_EDGES,
  stringsAsFactors = FALSE
)

write_csv_utf8_bom(
  summary_df,
  "static_MST_top60edges_summary_2009_2024.csv"
)
cat("\n✓ Network summary saved:",
    file.path(output_dir, "static_MST_top60edges_summary_2009_2024.csv"), "\n")
print(summary_df)

cat("\n=========================\n")
cat("✅ Static MST network construction complete (Top 60 edges strategy)!\n")
cat("All output files saved to:", output_dir, "\n")
cat("  - PNG format (300 DPI)\n")
cat("  - PDF format (vector, can be converted to PSD in Photoshop)\n")
cat("=========================\n")
