#!/usr/bin/env Rscript
# =====================================================
# Step 02a: Dynamic Network Analysis - Institution-First Approach
# Top institutions + their connected companies over time periods
# Based on original implementation from 04-01_topAA_inst_first.ipynb
# =====================================================

# Load required packages
library(readxl)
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

# Parameters
TOP_K_INST <- 30   # Number of institutions per period
TOP_K_COMP <- 30   # Number of companies per period

cat(strrep("=", 80), "\n")
cat("Step 02a: Dynamic Network Analysis (Institution-First)\n")
cat(strrep("=", 80), "\n\n")

# Setup
output_dir <- create_output_directory("02a_dynamic_inst_first")
write_csv_utf8_bom <- create_csv_writer(output_dir)

# Load data
cat("Loading network data...\n")
df_joined <- load_network_data()
time_periods <- get_time_periods()

cat("\nAnalyzing", length(time_periods), "time periods:\n")
for (name in names(time_periods)) {
  years <- time_periods[[name]]
  cat("  -", name, "(", years[1], "-", years[2], ")\n")
}

summary_list <- list()

# ===================== Main Processing Function =====================

process_period <- function(period_name, years) {
  cat("\n", strrep("=", 60), "\n")
  cat("Processing period:", period_name, " (", years[1], "-", years[2], ")\n")
  cat(strrep("=", 60), "\n")
  
  period_id <- gsub("-", "_", period_name)
  
  # Filter data for this period
  df_period <- df_joined %>%
    filter(year >= years[1], year <= years[2])
  
  cat("Total records in this period (full network):", nrow(df_period), "\n")
  if (nrow(df_period) == 0) {
    warning("No data for this period:", period_name)
    return(NULL)
  }
  
  # Aggregate within papers
  df_unique <- df_period %>%
    group_by(pmcid, AA_institution, COI_company) %>%
    summarise(weight_paper = sum(weight, na.rm = TRUE), .groups = "drop")
  
  cat("Unique edges after aggregation:", nrow(df_unique), "\n")
  
  # Create edge list
  edge_list <- df_unique %>%
    group_by(AA_institution, COI_company) %>%
    summarise(
      weight = sum(weight_paper, na.rm = TRUE),
      pmcid_count = n_distinct(pmcid),
      .groups = "drop"
    )
  
  # Build full network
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
  
  nodes_main_all <- V(g_main)$name
  
  # Calculate organization statistics
  organization_stats <- calculate_org_stats(df_unique)
  
  # Find top institutions (Institution-first approach)
  inst_stats_main <- organization_stats %>%
    filter(organization %in% nodes_main_all, aa_count > 0)
  
  if (nrow(inst_stats_main) == 0) {
    warning("No institutions in largest connected component:", period_name)
    return(NULL)
  }
  
  # Calculate degree centrality for institutions
  node_degrees <- degree(g_main)
  
  inst_top_tbl <- inst_stats_main %>%
    mutate(degree = node_degrees[organization]) %>%
    arrange(desc(degree), desc(aa_count)) %>%
    slice_head(n = TOP_K_INST)
  
  top_insts <- inst_top_tbl$organization
  
  file_inst_top <- sprintf("top%d_institutions_%s.csv", TOP_K_INST, period_id)
  write_csv_utf8_bom(inst_top_tbl, file_inst_top)
  cat("✓ Top", TOP_K_INST, " institutions saved\n")
  
  # Find top companies for these institutions
  comp_stats_for_top <- edge_list %>%
    filter(AA_institution %in% top_insts) %>%
    group_by(COI_company) %>%
    summarise(
      total_weight = sum(weight, na.rm = TRUE),
      total_pmcid = sum(pmcid_count, na.rm = TRUE),
      inst_count = n_distinct(AA_institution),
      .groups = "drop"
    ) %>%
    arrange(desc(total_weight), desc(total_pmcid))
  
  if (nrow(comp_stats_for_top) == 0) {
    warning("Top institutions have no company edges:", period_name)
    return(NULL)
  }
  
  comp_top_tbl <- comp_stats_for_top %>%
    slice_head(n = TOP_K_COMP) %>%
    rename(company = COI_company)
  
  top_comps <- comp_top_tbl$company
  
  file_comp_top <- sprintf("top%d_companies_for_institutions_%s.csv",
                           TOP_K_COMP, period_id)
  write_csv_utf8_bom(comp_top_tbl, file_comp_top)
  cat("✓ Top", TOP_K_COMP, " companies saved\n")
  
  # Extract subnetwork
  nodes_keep <- intersect(nodes_main_all, c(top_insts, top_comps))
  g_sub <- induced_subgraph(g_main, vids = V(g_main)[name %in% nodes_keep])
  
  cat("Initial subnetwork: nodes =", vcount(g_sub), " edges =", ecount(g_sub), "\n")
  
  # Remove isolated nodes (degree = 0)
  node_degrees_sub <- degree(g_sub)
  isolated_nodes <- V(g_sub)[node_degrees_sub == 0]$name
  
  if (length(isolated_nodes) > 0) {
    cat("⚠ Found", length(isolated_nodes), "isolated node(s), removing...\n")
    g_sub <- delete_vertices(g_sub, isolated_nodes)
    nodes_keep <- setdiff(nodes_keep, isolated_nodes)
  }
  
  nodes_sub <- vcount(g_sub)
  edges_sub <- ecount(g_sub)
  
  cat("Filtered subnetwork: nodes =", nodes_sub, " edges =", edges_sub, "\n")
  
  if (nodes_sub >= 2 && edges_sub > 0) {
    # Calculate positions
    node_positions <- calculate_river_positions(organization_stats, nodes_keep)
    
    # Get edge dataframe
    edge_df_sub <- igraph::as_data_frame(g_sub, what = "edges") %>%
      rename(from = from, to = to, weight = weight)
    
    # Save subnetwork edges
    file_edges_sub <- sprintf("subnetwork_edges_%s.csv", period_id)
    write_csv_utf8_bom(edge_df_sub, file_edges_sub)
    cat("✓ Subnetwork edges saved\n")
    
    # Create river plot
    cat("Creating river plot visualization...\n")
    top_k_label <- sprintf("Top %d institutions + Top %d companies", 
                           TOP_K_INST, TOP_K_COMP)
    p <- create_river_plot(node_positions, edge_df_sub, period_name, top_k_label)
    
    # Save plot
    plot_file <- sprintf("river_plot_institution_first_%s.png", period_id)
    plot_path <- file.path(output_dir, plot_file)
    ggsave(plot_path, plot = p, width = 16, height = 12, dpi = 60)
    cat("✓ River plot saved:", plot_file, "\n")
  } else {
    cat("⚠ Subnetwork too small, skipping visualization\n")
  }
  
  # Return summary
  return(data.frame(
    period = period_name,
    year_start = years[1],
    year_end = years[2],
    n_records = nrow(df_period),
    n_unique_edges = nrow(edge_list),
    n_nodes_full = vcount(g_full),
    n_edges_full = ecount(g_full),
    n_nodes_main = vcount(g_main),
    n_edges_main = ecount(g_main),
    n_nodes_sub = nodes_sub,
    n_edges_sub = edges_sub,
    n_top_institutions = length(top_insts),
    n_top_companies = length(top_comps)
  ))
}

# ===================== Process All Periods =====================

for (period_name in names(time_periods)) {
  years <- time_periods[[period_name]]
  summary <- process_period(period_name, years)
  if (!is.null(summary)) {
    summary_list[[period_name]] <- summary
  }
  cat("Period", period_name, "completed\n\n")
}

# ===================== Save Summary =====================

if (length(summary_list) > 0) {
  summary_df <- do.call(rbind, summary_list)
  write_csv_utf8_bom(summary_df, "analysis_summary.csv")
  
  cat("\n", strrep("=", 80), "\n")
  cat("✅ Analysis Complete!\n")
  cat(strrep("=", 80), "\n\n")
  
  cat("Summary statistics:\n")
  print(summary_df)
  
  cat("\nAll results saved to:", output_dir, "\n\n")
  cat("Generated files per period:\n")
  cat("  - top*_institutions_*.csv: Top institutions by degree centrality\n")
  cat("  - top*_companies_for_institutions_*.csv: Top companies connected to top institutions\n")
  cat("  - subnetwork_edges_*.csv: Edge list of subnetwork\n")
  cat("  - river_plot_institution_first_*.png: Network visualization\n")
  cat("  - analysis_summary.csv: Overall summary statistics\n")
} else {
  cat("\n⚠ No periods processed successfully\n")
}
