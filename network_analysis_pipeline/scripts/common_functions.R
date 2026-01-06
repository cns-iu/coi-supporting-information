# =====================================================
# Common Functions for Network Analysis
# Shared utilities for Institution, Company, and Both analyses
# =====================================================

# Load required packages
library(readxl)
library(igraph)
library(dplyr)
library(ggplot2)
library(ggrepel)

cat("✓ Common functions loaded successfully\n")

# ===== 1. UTF-8 BOM CSV writer =====
create_csv_writer <- function(output_dir) {
  function(df, filename) {
    full_path <- file.path(output_dir, filename)
    con <- file(full_path, open = "wb")
    on.exit(close(con), add = TRUE)
    writeBin(charToRaw("\ufeff"), con)
    write.table(
      df, con,
      sep = ",", row.names = FALSE, col.names = TRUE, qmethod = "double"
    )
  }
}

# ===== 2. Create timestamped output directory =====
create_output_directory <- function(prefix = "output") {
  timestamp <- format(Sys.time(), "%Y%m%d_%H%M%S")
  output_dir <- sprintf("%s_%s", prefix, timestamp)
  
  if (!dir.exists(output_dir)) {
    dir.create(output_dir, recursive = TRUE)
    cat("✓ Created output directory:", output_dir, "\n")
  } else {
    cat("✓ Output directory already exists:", output_dir, "\n")
  }
  
  return(output_dir)
}

# ===== 3. Load and prepare network data =====
load_network_data <- function(network_file = "../data/network.csv",
                              mapping_file = "../data/years.csv") {
  
  df_raw <- read.csv(network_file, stringsAsFactors = FALSE, check.names = FALSE, 
                     fileEncoding = "UTF-8-BOM")
  
  # Check required columns
  required_cols <- c("pmcid", "institution", "company", "weight")
  missing_cols <- setdiff(required_cols, colnames(df_raw))
  if (length(missing_cols) > 0) {
    stop(paste("Input file missing required columns:",
               paste(missing_cols, collapse = ", ")))
  }
  
  # Load year mapping
  map_raw <- read.csv(mapping_file, stringsAsFactors = FALSE, check.names = FALSE,
                      fileEncoding = "UTF-8-BOM")
  
  # Join and clean data
  df_joined <- df_raw %>%
    dplyr::mutate(
      pmcid = as.character(pmcid),
      weight = as.numeric(weight)  # Convert weight to numeric
    ) %>%
    dplyr::inner_join(
      map_raw %>% dplyr::mutate(pmcid = as.character(pmcid)),
      by = "pmcid"
    ) %>%
    dplyr::mutate(year = suppressWarnings(as.integer(year))) %>%
    dplyr::filter(!is.na(year)) %>%
    dplyr::rename(
      AA_institution = institution,
      COI_company = company
    ) %>%
    dplyr::filter(
      !is.na(AA_institution), AA_institution != "",
      !is.na(COI_company), COI_company != ""
    )
  
  cat("Total records with year:", nrow(df_joined), "\n")
  cat("Year range:", min(df_joined$year, na.rm = TRUE), "-", 
      max(df_joined$year, na.rm = TRUE), "\n")
  
  return(df_joined)
}

# ===== 4. Calculate organization statistics =====
calculate_org_stats <- function(df_unique) {
  inst_pmcid <- df_unique %>%
    dplyr::transmute(organization = AA_institution, pmcid) %>%
    dplyr::distinct()
  
  comp_pmcid <- df_unique %>%
    dplyr::transmute(organization = COI_company, pmcid) %>%
    dplyr::distinct()
  
  org_total <- dplyr::bind_rows(inst_pmcid, comp_pmcid) %>%
    dplyr::distinct() %>%
    dplyr::group_by(organization) %>%
    dplyr::summarise(total_count = dplyr::n_distinct(pmcid), .groups = "drop")
  
  aa_counts <- df_unique %>%
    dplyr::group_by(AA_institution) %>%
    dplyr::summarise(aa_count = dplyr::n_distinct(pmcid), .groups = "drop") %>%
    dplyr::rename(organization = AA_institution)
  
  coi_counts <- df_unique %>%
    dplyr::group_by(COI_company) %>%
    dplyr::summarise(coi_count = dplyr::n_distinct(pmcid), .groups = "drop") %>%
    dplyr::rename(organization = COI_company)
  
  organization_stats <- org_total %>%
    dplyr::left_join(aa_counts, by = "organization") %>%
    dplyr::left_join(coi_counts, by = "organization") %>%
    dplyr::mutate(
      aa_count = ifelse(is.na(aa_count), 0L, aa_count),
      coi_count = ifelse(is.na(coi_count), 0L, coi_count),
      type = dplyr::case_when(
        aa_count > 0 & coi_count == 0 ~ "AA_only",
        aa_count == 0 & coi_count > 0 ~ "COI_only",
        aa_count > 0 & coi_count > 0 ~ "Shared",
        TRUE ~ "Other"
      )
    )
  
  return(organization_stats)
}

# ===== 5. Create river plot layout positions =====
calculate_river_positions <- function(organization_stats, nodes_keep) {
  organization_stats %>%
    dplyr::filter(organization %in% nodes_keep) %>%
    dplyr::mutate(
      x = dplyr::case_when(
        type == "COI_only" ~ 1,
        type == "AA_only" ~ 100,
        type == "Shared" ~ 1 + 99 * (aa_count / pmax(aa_count + coi_count, 1)),
        TRUE ~ 50
      )
    ) %>%
    dplyr::group_by(type) %>%
    dplyr::mutate(y = seq(1, 100, length.out = dplyr::n())) %>%
    dplyr::ungroup() %>%
    dplyr::select(organization, x, y, type, total_count)
}

# ===== 6. Create river plot =====
create_river_plot <- function(node_positions, edge_df, period_name, top_k_label) {
  # Separate self-loops from regular edges
  edges_loop <- edge_df %>% dplyr::filter(from == to)
  edges_noloop <- edge_df %>% dplyr::filter(from != to)
  
  # Prepare edge coordinates
  valid_edges <- edges_noloop %>%
    dplyr::filter(
      from %in% node_positions$organization,
      to %in% node_positions$organization
    ) %>%
    dplyr::left_join(node_positions, by = c("from" = "organization")) %>%
    dplyr::rename(from_x = x, from_y = y) %>%
    dplyr::left_join(node_positions, by = c("to" = "organization")) %>%
    dplyr::rename(to_x = x, to_y = y)
  
  # Nodes with self-loops (for halo effect)
  nodes_with_loop <- node_positions %>%
    dplyr::filter(organization %in% edges_loop$from)
  
  # Create plot
  p <- ggplot2::ggplot() +
    ggplot2::geom_curve(
      data = valid_edges,
      ggplot2::aes(x = from_x, xend = to_x, y = from_y, yend = to_y),
      curvature = 0.2, color = "gray70", size = 1, alpha = 0.5
    ) +
    ggplot2::geom_point(
      data = node_positions,
      ggplot2::aes(x = x, y = y, color = type, size = total_count),
      alpha = 0.8
    ) +
    ggplot2::geom_point(
      data = nodes_with_loop,
      ggplot2::aes(x = x, y = y),
      shape = 21, stroke = 1.2, size = 7, fill = NA, color = "black"
    ) +
    ggrepel::geom_text_repel(
      data = node_positions,
      ggplot2::aes(x = x, y = y, label = organization, color = type),
      size = 6, max.overlaps = 50, segment.size = 0.2, min.segment.length = 0.1
    ) +
    ggplot2::scale_color_manual(
      values = c(
        "COI_only" = "#1f77b4", "Shared" = "#2ca02c",
        "AA_only" = "#d62728", "Other" = "grey50"
      )
    ) +
    ggplot2::scale_size_continuous(name = "Number of articles", range = c(2, 10)) +
    ggplot2::labs(
      x = paste0("AA–institution–COI-company network (largest component, ",
                 period_name, ", ", top_k_label, ")"),
      y = " "
    ) +
    ggplot2::theme_minimal() +
    ggplot2::theme(
      legend.position = "bottom",
      axis.text.y = ggplot2::element_blank(),
      axis.ticks.y = ggplot2::element_blank(),
      panel.grid.major.y = ggplot2::element_blank(),
      panel.grid.minor.y = ggplot2::element_blank()
    ) +
    ggplot2::annotate("text", x = 1, y = 105, label = "COI_only", size = 6,
                      color = "#1f77b4", fontface = "bold") +
    ggplot2::annotate("text", x = 50, y = 105, label = "Both", size = 6,
                      color = "#2ca02c", fontface = "bold") +
    ggplot2::annotate("text", x = 100, y = 105, label = "AA_only", size = 6,
                      color = "#d62728", fontface = "bold") +
    ggplot2::annotate("segment", x = 1, xend = 100, y = 102, yend = 102,
                      color = "gray50", size = 0.5, linetype = "dashed") +
    ggplot2::annotate("text", x = 1, y = 103, label = "0% AA", size = 6, color = "gray30") +
    ggplot2::annotate("text", x = 25, y = 103, label = "25% AA", size = 6, color = "gray30") +
    ggplot2::annotate("text", x = 50, y = 103, label = "50% AA", size = 6, color = "gray30") +
    ggplot2::annotate("text", x = 75, y = 103, label = "75% AA", size = 6, color = "gray30") +
    ggplot2::annotate("text", x = 100, y = 103, label = "100% AA", size = 6, color = "gray30")
  
  return(p)
}

# ===== 7. Standard time periods =====
get_time_periods <- function() {
  list(
    "2009-2012" = c(2009, 2012),
    "2013-2016" = c(2013, 2016),
    "2017-2020" = c(2017, 2020),
    "2021-2024" = c(2021, 2024)
  )
}
