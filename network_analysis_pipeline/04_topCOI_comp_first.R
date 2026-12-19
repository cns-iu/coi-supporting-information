#!/usr/bin/env Rscript
# Fig. 10: per period, top 30 COI-companies by degree, then the top 30 AA-institutions by weight to them; river plots.


suppressPackageStartupMessages({
  library(igraph)
  library(dplyr)
  library(ggplot2)
  library(ggrepel)
  library(ggnewscale) 
})

# -----------------------
# Parameters
# -----------------------
TOP_K_INST <- 30
TOP_K_COMP <- 30

# Rank mode for selecting Company nodes:
#   "DEGREE" or "STRENGTH" (weighted degree)
COMP_RANK_MODE <- "DEGREE"

# Time periods
TIME_PERIODS <- list(
  "2009-2012" = c(2009, 2012),
  "2013-2016" = c(2013, 2016),
  "2017-2020" = c(2017, 2020),
  "2021-2024" = c(2021, 2024)
)

# Input files (edit if needed) - Pipeline data file paths
NETWORK_FILE <- "data/network.csv"
MAPPING_FILE <- "data/pmcid_year.csv"

# Output folder prefix
OUT_PREFIX <- "TopCompany_degree_then_TopAA_weight"

# Plot tuning (avoid ggrepel heavy compute)
REPEL_MAX_OVERLAPS <- 60
REPEL_MAX_ITER <- 20000
REPEL_MAX_TIME <- 1.5   # seconds
REPEL_FORCE <- 0.5

# -----------------------
# Helpers
# -----------------------
create_output_directory <- function(prefix = "output") {
  timestamp <- format(Sys.time(), "%Y%m%d_%H%M%S")
  outdir <- sprintf("%s_%s", prefix, timestamp)
  if (!dir.exists(outdir)) dir.create(outdir, recursive = TRUE)
  message("✓ Output directory: ", outdir)
  outdir
}

write_csv_utf8_bom <- function(df, path) {
  con <- file(path, open = "wb")
  on.exit(close(con), add = TRUE)
  writeBin(charToRaw("\ufeff"), con)
  write.table(df, con, sep = ",", row.names = FALSE, col.names = TRUE, qmethod = "double")
}

load_network_data <- function(network_file, mapping_file) {
  if (!file.exists(network_file)) stop("NETWORK_FILE not found: ", network_file)
  if (!file.exists(mapping_file)) stop("MAPPING_FILE not found: ", mapping_file)

  df_raw <- read.csv(network_file, stringsAsFactors = FALSE, check.names = FALSE)
  required_cols <- c("pmcid", "institution", "O-NORM_new", "weight")
  missing <- setdiff(required_cols, colnames(df_raw))
  if (length(missing) > 0) stop("Network file missing columns: ", paste(missing, collapse = ", "))

  map_raw <- read.csv(mapping_file, stringsAsFactors = FALSE, check.names = FALSE)
  if (!("pmcid" %in% colnames(map_raw))) stop("Mapping file missing column: pmcid")
  if (!("year" %in% colnames(map_raw))) stop("Mapping file missing column: year")

  df_joined <- df_raw %>%
    mutate(
      pmcid = as.character(pmcid),
      weight = suppressWarnings(as.numeric(weight))
    ) %>%
    inner_join(map_raw %>% mutate(pmcid = as.character(pmcid)), by = "pmcid") %>%
    mutate(year = suppressWarnings(as.integer(year))) %>%
    filter(!is.na(year)) %>%
    rename(
      AA_institution = institution,
      COI_company = `O-NORM_new`
    ) %>%
    filter(
      !is.na(AA_institution), AA_institution != "",
      !is.na(COI_company), COI_company != "",
      !is.na(weight)
    )

  message("✓ Joined rows with year: ", nrow(df_joined))
  df_joined
}

calculate_org_stats <- function(df_unique) {
  # df_unique: pmcid, AA_institution, COI_company, weight_paper
  inst_pmcid <- df_unique %>%
    transmute(organization = AA_institution, pmcid) %>%
    distinct()

  comp_pmcid <- df_unique %>%
    transmute(organization = COI_company, pmcid) %>%
    distinct()

  org_total <- bind_rows(inst_pmcid, comp_pmcid) %>%
    distinct() %>%
    group_by(organization) %>%
    summarise(total_count = n_distinct(pmcid), .groups = "drop")

  aa_counts <- df_unique %>%
    group_by(AA_institution) %>%
    summarise(aa_count = n_distinct(pmcid), .groups = "drop") %>%
    rename(organization = AA_institution)

  coi_counts <- df_unique %>%
    group_by(COI_company) %>%
    summarise(coi_count = n_distinct(pmcid), .groups = "drop") %>%
    rename(organization = COI_company)

  org_total %>%
    left_join(aa_counts, by = "organization") %>%
    left_join(coi_counts, by = "organization") %>%
    mutate(
      aa_count = ifelse(is.na(aa_count), 0L, aa_count),
      coi_count = ifelse(is.na(coi_count), 0L, coi_count),
      type = case_when(
        aa_count > 0 & coi_count == 0 ~ "AA_only",
        aa_count == 0 & coi_count > 0 ~ "COI_only",
        aa_count > 0 & coi_count > 0 ~ "Shared",
        TRUE ~ "Other"
      )
    )
}

calculate_river_positions <- function(organization_stats, nodes_keep) {
  organization_stats %>%
    filter(organization %in% nodes_keep) %>%
    mutate(
      # AA on right (x=100), COI on left (x=1), Shared in between
      x = case_when(
        type == "COI_only" ~ 1,
        type == "AA_only" ~ 100,
        type == "Shared" ~ 1 + 99 * (aa_count / pmax(aa_count + coi_count, 1)),
        TRUE ~ 50
      )
    ) %>%
    group_by(type) %>%
    mutate(y = seq(1, 100, length.out = n())) %>%
    ungroup() %>%
    mutate(
      # Dynamic font size adjustment based on label length
      label_size = case_when(
        nchar(organization) > 80 ~17,   # Extra long labels use size 17
        nchar(organization) > 60 ~ 17,   # Long labels use size 17
        TRUE ~ 25                        # Normal labels use size 25
      )
    ) %>%
    select(organization, label_size, x, y, type, total_count)
}

create_river_plot <- function(node_positions, edge_df, period_name, top_k_label) {
  # edge_df columns: from, to, weight
  edges_loop <- edge_df %>% filter(from == to)
  edges_noloop <- edge_df %>% filter(from != to)

  valid_edges <- edges_noloop %>%
    filter(from %in% node_positions$organization, to %in% node_positions$organization) %>%
    left_join(node_positions, by = c("from" = "organization")) %>%
    rename(from_x = x, from_y = y) %>%
    left_join(node_positions, by = c("to" = "organization")) %>%
    rename(to_x = x, to_y = y) %>%
    mutate(
      weight_display = sqrt(weight)  # Sqrt transform to enhance low weight edge visibility
    )

  nodes_with_loop <- node_positions %>% filter(organization %in% edges_loop$from)

  ggplot() +
    # Edges: use thickness, color gradient and alpha for weight
    geom_curve(
      data = valid_edges,
      aes(x = from_x, xend = to_x, y = from_y, yend = to_y,
          size = weight_display,      # Edge thickness represents weight
          color = weight,             # Edge color represents weight (continuous variable)
          alpha = weight),            # Edge alpha also represents weight
      curvature = 0.2
    ) +
    scale_size_continuous(
      name = "Edge thickness",
      range = c(0.5, 4.5),
      guide = "none"                  # Hide thickness legend, keep color legend
    ) +
    scale_color_gradient(
      name = "Edge weight",
      low = "gray80",
      high = "navy",
      guide = guide_colorbar(
        order = 3,
        barwidth = 35,
        barheight = 2,
        label.position = "bottom",
        title.position = "top",
        title.hjust = 0.5,
        label.hjust = 0.5,
        frame.colour = "black",
        ticks.colour = "black",
        title.theme = element_text(size = 60),
        label.theme = element_text(size = 50)
      )
    ) +
    scale_alpha_continuous(
      range = c(0.8, 1.0),
      guide = "none"  # Hide alpha legend
    ) +
    ggnewscale::new_scale_color() +  # Reset color mapping for nodes
    ggnewscale::new_scale("size") +  # Reset size mapping for nodes
    geom_point(
      data = node_positions,
      aes(x = x, y = y, fill = type, size = total_count),  # Use fill instead of color
      shape = 21,  # Use fillable circles
      color = "white",  # White border
      stroke = 0.5,
      alpha = 0.8
    ) +
    geom_point(
      data = nodes_with_loop,
      aes(x = x, y = y),
      shape = 21, stroke = 1.2, size = 7, fill = NA, color = "black"
    ) +
    ggrepel::geom_text_repel(
      data = node_positions %>% mutate(label_size_text = label_size),
      aes(x = x, y = y, label = organization, color = type),
      size = node_positions$label_size,  # Use size value directly, not through aes mapping
      max.overlaps = REPEL_MAX_OVERLAPS,
      max.iter = REPEL_MAX_ITER,
      max.time = REPEL_MAX_TIME,
      force = REPEL_FORCE,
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
        override.aes = list(size = 20, shape = 21, color = "white", stroke = 0.5),
        title.position = "top",
        title.hjust = 0.5
      )
    ) +
    scale_size_continuous(
      name = "Number of publications",
      range = c(10, 30),
      breaks = scales::pretty_breaks(n = 5),
      guide = guide_legend(
        order = 2,
        override.aes = list(shape = 21, fill = "gray60", color = "white", stroke = 0.5),
        title.position = "top",
        title.hjust = 0.5
      )
    ) +
    labs(
      x = paste0("COI-company–AA-institution linkage network (", period_name, ")"),
      y = " "
    ) +
    theme_minimal(base_size = 24) +
    theme(
      legend.position = "bottom",
      legend.box = "horizontal",
      legend.spacing.x = unit(2, "cm"),
      legend.spacing.y = unit(0.8, "cm"),
      legend.text = element_text(size = 60),
      legend.title = element_text(size = 60, margin = margin(b = 8)),
      legend.key.width = unit(1.8, "cm"),
      legend.key.height = unit(1.2, "cm"),
      legend.margin = margin(t = 20, b = 5),
      legend.box.margin = margin(t = 15, b = 5),
      legend.box.spacing = unit(1.5, "cm"),
      plot.margin = margin(t = 10, r = 10, b = 30, l = 10, unit = "pt"),
      axis.title.x = element_text(size = 60,  margin = margin(t = 20, b = 15)),
      axis.text.y = element_blank(),
      axis.text.x = element_text(size = 50),
      axis.ticks.y = element_blank(),
      panel.grid.major.y = element_blank(),
      panel.grid.minor.y = element_blank()
    ) +
    annotate("text", x = 1, y = 105, label = "COI_only", size = 20,
             color = "#1f77b4", fontface = "bold") +
    annotate("text", x = 50, y = 105, label = "Shared", size = 20,
             color = "#2ca02c", fontface = "bold") +
    annotate("text", x = 100, y = 105, label = "AA_only", size = 20,
             color = "#d62728", fontface = "bold") +
    annotate("segment", x = 1, xend = 100, y = 102, yend = 102,
             color = "gray50", size = 0.5, linetype = "dashed") +
    annotate("text", x = 1, y = 103, label = "0% AA", size = 20, color = "gray30") +
    annotate("text", x = 25, y = 103, label = "25% AA", size = 20, color = "gray30") +
    annotate("text", x = 50, y = 103, label = "50% AA", size = 20, color = "gray30") +
    annotate("text", x = 75, y = 103, label = "75% AA", size = 20, color = "gray30") +
    annotate("text", x = 100, y = 103, label = "100% AA", size = 20, color = "gray30")
}

# -----------------------
# Main per-period workflow
# -----------------------
process_period <- function(df_joined, period_name, years, outdir) {
  message("\n==============================")
  message("Processing period: ", period_name, " (", years[1], "-", years[2], ")")
  message("==============================")

  period_id <- gsub("-", "_", period_name)

  # 1) Filter by year
  df_period <- df_joined %>%
    filter(year >= years[1], year <= years[2])

  message("Rows in this period (raw rows): ", nrow(df_period))
  if (nrow(df_period) == 0) return(NULL)

  # 2) Paper-level aggregation
  df_unique <- df_period %>%
    group_by(pmcid, AA_institution, COI_company) %>%
    summarise(weight_paper = sum(weight, na.rm = TRUE), .groups = "drop")

  # 3) Edge list aggregated across papers
  edge_list <- df_unique %>%
    group_by(AA_institution, COI_company) %>%
    summarise(
      weight = sum(weight_paper, na.rm = TRUE),
      pmcid_count = n_distinct(pmcid),
      .groups = "drop"
    )

  # 4) Build undirected weighted graph
  g_full <- graph_from_data_frame(
    edge_list %>% transmute(from = AA_institution, to = COI_company, weight = weight),
    directed = FALSE
  )
  E(g_full)$weight <- edge_list$weight
  message("Full graph: nodes=", vcount(g_full), " edges=", ecount(g_full))

  # 5) Largest connected component
  comps <- components(g_full)
  main_id <- which.max(comps$csize)
  g_main <- induced_subgraph(g_full, vids = which(comps$membership == main_id))
  nodes_main <- V(g_main)$name
  message("Main component: nodes=", vcount(g_main), " edges=", ecount(g_main))

  # 6) Identify Company nodes in this period (from COI_company column only)
  comp_nodes_period <- df_unique %>%
    distinct(COI_company) %>%
    pull(COI_company)

  comp_nodes_main <- intersect(nodes_main, comp_nodes_period)
  if (length(comp_nodes_main) == 0) {
    warning("No Company nodes in main component for: ", period_name)
    return(NULL)
  }

  # 7) Degree + strength on the COI-company side only. A shared entity is one node in the graph, so its total degree
  #    also counts the companies it is linked to as an AA-institution; ranking by total degree would mix the two roles
  #    (same rule as in 03_topAA_inst_first.R). degree = distinct partners linked as a COI-company (self-links excluded);
  #    strength = their weight.
  side_edges <- edge_list %>% filter(AA_institution %in% nodes_main, COI_company %in% nodes_main)
  deg_tbl <- side_edges %>% filter(AA_institution != COI_company) %>% count(COI_company, name = "d")
  str_tbl <- side_edges %>% group_by(COI_company) %>% summarise(s = sum(weight), .groups = "drop")
  node_degree <- setNames(rep(0, length(nodes_main)), nodes_main)
  node_degree[deg_tbl$COI_company] <- deg_tbl$d
  node_strength <- setNames(rep(0, length(nodes_main)), nodes_main)
  node_strength[str_tbl$COI_company] <- str_tbl$s

  # 8) Org stats (for total_count tie-break)
  organization_stats <- calculate_org_stats(df_unique)

  # 9) Top Company by degree (or strength) within main component
  comp_tbl <- tibble(
    COI_company = comp_nodes_main,
    degree   = as.numeric(node_degree[comp_nodes_main]),
    strength = as.numeric(node_strength[comp_nodes_main])
  ) %>%
    left_join(
      organization_stats %>% transmute(COI_company = organization, total_count),
      by = "COI_company"
    ) %>%
    mutate(total_count = ifelse(is.na(total_count), 0, total_count))
  
  if (COMP_RANK_MODE == "STRENGTH") {
    comp_tbl <- comp_tbl %>% arrange(desc(strength), desc(degree), desc(total_count))
  } else {
    comp_tbl <- comp_tbl %>% arrange(desc(degree), desc(strength), desc(total_count))
  }

  comp_top_tbl <- comp_tbl %>% slice_head(n = TOP_K_COMP)
  top_comp <- comp_top_tbl$COI_company
  
  file_topcomp <- sprintf("TopComp_top%d_by_%s_%s.csv", TOP_K_COMP, tolower(COMP_RANK_MODE), period_id)
  write_csv_utf8_bom(comp_top_tbl, file.path(outdir, file_topcomp))
  message("✓ Saved TopComp: ", file.path(outdir, file_topcomp))

  # 10) Top AA institutions by total weight to TopComp
  df_unique_top <- df_unique %>%
    filter(
      COI_company %in% top_comp,
      COI_company %in% nodes_main,
      AA_institution %in% nodes_main
    )

  aa_top_tbl <- df_unique_top %>%
    group_by(AA_institution) %>%
    summarise(
      total_weight = sum(weight_paper, na.rm = TRUE),
      total_pmcid  = n_distinct(pmcid),
      comp_count   = n_distinct(COI_company),
      .groups = "drop"
    ) %>%
    arrange(desc(total_weight), desc(total_pmcid), desc(comp_count)) %>%
    slice_head(n = TOP_K_INST)
  
  if (nrow(aa_top_tbl) == 0) {
    warning("No institutions connected to TopComp for: ", period_name)
    return(NULL)
  }

  top_aa <- aa_top_tbl$AA_institution
  file_topaa <- sprintf("TopAA_top%d_by_weight_to_TopComp_%s.csv", TOP_K_INST, period_id)
  write_csv_utf8_bom(aa_top_tbl, file.path(outdir, file_topaa))
  message("✓ Saved TopAA: ", file.path(outdir, file_topaa))

  # 11) Subnetwork induced on (TopComp ∪ TopAA) within main component
  nodes_keep <- intersect(nodes_main, c(top_comp, top_aa))
  g_sub <- induced_subgraph(g_main, vids = V(g_main)[name %in% nodes_keep])
  message("Subgraph before isolate removal: nodes=", vcount(g_sub), " edges=", ecount(g_sub))

  # Remove isolates
  deg_sub <- degree(g_sub, loops = FALSE)
  isolates <- V(g_sub)[deg_sub == 0]$name
  isolates_n <- length(isolates)
  if (isolates_n > 0) {
    g_sub <- delete_vertices(g_sub, isolates)
  }
  nodes_keep2 <- V(g_sub)$name
  message("Subgraph after isolate removal:  nodes=", vcount(g_sub), " edges=", ecount(g_sub),
          " isolates_removed=", isolates_n)

  # 12) Export edges (direction-safe: AA_institution -> COI_company from edge_list)
  edge_export <- edge_list %>%
    filter(AA_institution %in% nodes_keep2, COI_company %in% nodes_keep2) %>%
    select(AA_institution, COI_company, weight, pmcid_count)

  edge_file <- sprintf("Subnetwork_edges_TopComp%d_TopAA%d_%s.csv", TOP_K_COMP, TOP_K_INST, period_id)
  write_csv_utf8_bom(edge_export, file.path(outdir, edge_file))
  message("✓ Saved edges: ", file.path(outdir, edge_file))

  # 13) Export nodes
  node_export <- organization_stats %>%
    filter(organization %in% nodes_keep2) %>%
    transmute(
      node = organization,
      type = type,
      node_weight = total_count,
      aa_count = aa_count,
      coi_count = coi_count
    )

  node_file <- sprintf("Subnetwork_nodes_TopComp%d_TopAA%d_%s.csv", TOP_K_COMP, TOP_K_INST, period_id)
  write_csv_utf8_bom(node_export, file.path(outdir, node_file))
  message("✓ Saved nodes: ", file.path(outdir, node_file))

  # 14) Plot river
  if (vcount(g_sub) >= 2 && ecount(g_sub) > 0) {
    node_positions <- calculate_river_positions(organization_stats, nodes_keep2)

    edge_df_sub <- igraph::as_data_frame(g_sub, what = "edges") %>%
      as.data.frame(stringsAsFactors = FALSE)
    colnames(edge_df_sub)[1:3] <- c("from", "to", "weight")

    top_k_label <- sprintf("TopComp=%d (%s), TopAA=%d (weight-to-TopComp)",
                           TOP_K_COMP, COMP_RANK_MODE, TOP_K_INST)
    p <- create_river_plot(node_positions, edge_df_sub, period_name, top_k_label)

    fig_name <- sprintf("River_TopComp%d_TopAA%d_%s.png", TOP_K_COMP, TOP_K_INST, period_id)
    fig_name_pdf <- gsub("\\.png$", ".pdf", fig_name)
    
    ggsave(file.path(outdir, fig_name), plot = p, width = 40, height = 48, dpi = 300)
    ggsave(file.path(outdir, fig_name_pdf), plot = p, width = 40, height = 48, device = cairo_pdf)
    
    message("✓ Saved plot: ", file.path(outdir, fig_name))
  } else {
    message("⚠ Subnetwork too small after isolate removal; skip plot.")
  }

  # 15) Summary row
  data.frame(
    period = period_name,
    year_from = years[1],
    year_to = years[2],
    rows_period = nrow(df_period),
    nodes_full = vcount(g_full),
    edges_full = ecount(g_full),
    nodes_main = vcount(g_main),
    edges_main = ecount(g_main),
    topComp_selected = length(top_comp),
    topAA_selected = length(top_aa),
    nodes_sub_final = vcount(g_sub),
    edges_sub_final = ecount(g_sub),
    isolates_removed = isolates_n,
    comp_rank_mode = COMP_RANK_MODE,
    stringsAsFactors = FALSE
  )
}

# -----------------------
# Run
# -----------------------
main <- function() {
  outdir <- create_output_directory(OUT_PREFIX)

  df_joined <- load_network_data(NETWORK_FILE, MAPPING_FILE)

  summary_list <- list()
  for (nm in names(TIME_PERIODS)) {
    res <- process_period(df_joined, nm, TIME_PERIODS[[nm]], outdir)
    if (!is.null(res)) summary_list[[nm]] <- res
  }

  if (length(summary_list) > 0) {
    summary_df <- bind_rows(summary_list)
    summary_file <- "Summary_by_period.csv"
    write_csv_utf8_bom(summary_df, file.path(outdir, summary_file))
    message("\n✓ Summary saved: ", file.path(outdir, summary_file))
    print(summary_df)
  } 

  message("\n=========================")
  message("✅ All done!")
  message("All output files saved to: ", outdir)
  message("=========================")
}
main()
