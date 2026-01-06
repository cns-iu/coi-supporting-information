#!/bin/bash
# ===========================================================================================
# Run All Network Analysis Scripts
# ===========================================================================================

set -e  # Exit on error

echo "=============================================================================="
echo "Network Analysis Pipeline - Full Execution"
echo "=============================================================================="
echo ""

cd "$(dirname "$0")"  # Change to script directory

# Check if Rscript is available
if ! command -v Rscript &> /dev/null; then
    echo "Error: Rscript not found. Please install R."
    exit 1
fi

# Check if Python is available
if ! command -v python3 &> /dev/null; then
    echo "Error: Python 3 not found. Please install Python 3."
    exit 1
fi

echo "Starting analysis..."
echo ""

# Step 0: Build network if needed
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 0/3: Build Institution-Company Network"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

if [ ! -f "../data/network.csv" ]; then
    echo "network.csv not found. Building network from scratch..."
    python3 01_build_network.py
    if [ $? -ne 0 ]; then
        echo "❌ Network building failed!"
        exit 1
    fi
else
    echo "✓ network.csv exists ($(du -h ../data/network.csv | cut -f1))"
    echo "  To rebuild, delete ../data/network.csv and run again"
fi
echo ""

# Run 02a: Dynamic Network (Institution-First)
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 1/3: Dynamic Network Analysis (Institution-First)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
Rscript 02a_dynamic_network_institution_first.R
echo ""

# Run 02b: Dynamic Network (Company-First)
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 2/3: Dynamic Network Analysis (Company-First)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
Rscript 02b_dynamic_network_company_first.R
echo ""

# Run 03: Static Network (MST)
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "Step 3/3: Static Network Analysis (MST)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
Rscript 03_static_network_mst.R
echo ""

echo "=============================================================================="
echo "✓ All analyses completed successfully!"
echo "=============================================================================="
echo ""
echo "Output directories:"
ls -td ../outputs/*/ 2>/dev/null | head -3 | while read dir; do
    echo "  • $(basename "$dir")"
done
echo ""
echo "View results in the outputs/ directory."
