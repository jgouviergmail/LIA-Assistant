#!/bin/bash
################################################################################
# Prepare Prometheus Configuration for Environment
################################################################################
#
# This script renders Prometheus alert templates with environment-specific
# thresholds before starting Docker containers.
#
# Usage:
#   ./prepare_config.sh [environment] [output]
#
# Arguments:
#   environment: production | staging | development (default: development)
#   output:      where to write the render (default: the file the environment's
#                stack mounts; staging has none in this repository, so name one)
#
# Each environment renders to the file ITS stack loads (ADR-119 amendment
# 2026-12-04 (b)), never to another's:
#   production  -> alerts-core.yml              the deployment ships it as committed
#   development -> alerts-core.development.yml  docker-compose.dev.yml mounts it
#                                               where prometheus.yml reads the core
# Until then every stack loaded the production render, and a run with no
# argument wrote development thresholds over it.
#
# Process:
#   1. Detects environment (from arg or $ENVIRONMENT)
#   2. Loads thresholds from thresholds/{environment}.env
#   3. Renders alerts-core.yml.template -> the environment's render
#   4. Checks the generated file
#
# alerts-core.yml is the only rule file with a template, and the only alert file
# Prometheus loads (ADR-119). The legacy alerts.yml / alert_rules.yml and their
# templates were deleted on 2026-12-04: nothing loaded them, their thresholds
# had been left impossible by a blind multiplier, and an alert added to one of
# them shipped once without ever being able to fire.
#
# Requirements:
#   - Python 3.10+ with jinja2, pyyaml, python-dotenv
#   - Template file: alerts-core.yml.template
#   - Threshold files: thresholds/{production,staging,development}.env
#
# Author: Infrastructure Team
# Date: 2025-11-23
################################################################################

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Default environment
ENVIRONMENT="${1:-${ENVIRONMENT:-development}}"

# Validate environment
case "$ENVIRONMENT" in
    production|staging|development)
        ;;
    *)
        echo -e "${RED}ERROR: Invalid environment '${ENVIRONMENT}'${NC}"
        echo "Usage: $0 [production|staging|development]"
        exit 1
        ;;
esac

echo "================================================================================"
echo "PREPARE PROMETHEUS CONFIGURATION - ${ENVIRONMENT}"
echo "================================================================================"
echo ""

# Check if threshold file exists
THRESHOLD_FILE="${SCRIPT_DIR}/thresholds/${ENVIRONMENT}.env"
if [ ! -f "$THRESHOLD_FILE" ]; then
    echo -e "${RED}ERROR: Threshold file not found: ${THRESHOLD_FILE}${NC}"
    exit 1
fi

echo -e "${GREEN}[1/3] Loading thresholds from: ${THRESHOLD_FILE}${NC}"
# Count thresholds
THRESHOLD_COUNT=$(grep -c "^ALERT_" "$THRESHOLD_FILE" || true)
echo "      Found ${THRESHOLD_COUNT} threshold variables"
echo ""

# Check if render_alerts.py exists
if [ ! -f "${SCRIPT_DIR}/render_alerts.py" ]; then
    echo -e "${RED}ERROR: render_alerts.py not found${NC}"
    exit 1
fi

# Check if the template exists
ALERTS_CORE_TEMPLATE="${SCRIPT_DIR}/alerts-core.yml.template"

if [ ! -f "$ALERTS_CORE_TEMPLATE" ]; then
    echo -e "${RED}ERROR: Template not found: ${ALERTS_CORE_TEMPLATE}${NC}"
    exit 1
fi

# Detect Python command — prefer the repo venv (has jinja2/pyyaml/python-dotenv),
# fall back to system python3/python.
REPO_ROOT="${SCRIPT_DIR}/../../.."
if [ -x "${REPO_ROOT}/apps/api/.venv/Scripts/python.exe" ]; then
    PYTHON_CMD="${REPO_ROOT}/apps/api/.venv/Scripts/python.exe"
elif [ -x "${REPO_ROOT}/apps/api/.venv/bin/python" ]; then
    PYTHON_CMD="${REPO_ROOT}/apps/api/.venv/bin/python"
elif command -v python3 &> /dev/null; then
    PYTHON_CMD=python3
elif command -v python &> /dev/null; then
    PYTHON_CMD=python
else
    echo -e "${RED}ERROR: Python not found${NC}"
    exit 1
fi

# The render each stack mounts; staging is loaded by no stack in this repository.
case "$ENVIRONMENT" in
    production) DEFAULT_OUTPUT="${SCRIPT_DIR}/alerts-core.yml" ;;
    development) DEFAULT_OUTPUT="${SCRIPT_DIR}/alerts-core.development.yml" ;;
    staging) DEFAULT_OUTPUT="" ;;
esac
OUTPUT_FILE="${2:-$DEFAULT_OUTPUT}"
if [ -z "$OUTPUT_FILE" ]; then
    echo -e "${RED}ERROR: no stack in this repository loads a ${ENVIRONMENT} render${NC}"
    echo "Name where to write it: $0 ${ENVIRONMENT} <output-file>"
    exit 1
fi
OUTPUT_NAME="$(basename "$OUTPUT_FILE")"

echo -e "${GREEN}[2/3] Rendering ${OUTPUT_NAME} (ADR-119 — the only alert rules there are)${NC}"
$PYTHON_CMD "${SCRIPT_DIR}/render_alerts.py" \
    --env-file "$THRESHOLD_FILE" \
    --template "$ALERTS_CORE_TEMPLATE" \
    --output "$OUTPUT_FILE"

if [ $? -ne 0 ]; then
    echo -e "${RED}ERROR: Failed to render ${OUTPUT_NAME}${NC}"
    exit 1
fi
echo ""

echo -e "${GREEN}[3/3] Checking the generated file${NC}"
if [ -f "$OUTPUT_FILE" ]; then
    ALERTS_CORE_LINES=$(wc -l < "$OUTPUT_FILE")
    ALERTS_CORE_ALERTS=$(grep -c "alert:" "$OUTPUT_FILE" || true)
    echo "      ${OUTPUT_NAME}: ${ALERTS_CORE_LINES} lines, ${ALERTS_CORE_ALERTS} alerts (${ENVIRONMENT} thresholds)"
else
    echo -e "${RED}ERROR: ${OUTPUT_NAME} was not generated${NC}"
    exit 1
fi

echo ""
echo "================================================================================"
echo -e "${GREEN}SUCCESS${NC} - Prometheus configuration prepared for ${ENVIRONMENT}"
echo "================================================================================"
echo ""
echo "File generated:"
echo "  - ${OUTPUT_FILE} (${ALERTS_CORE_ALERTS} alerts, ${ENVIRONMENT} thresholds) (ADR-119)"
echo ""
echo "Next steps:"
echo "  1. Review the generated file"
echo "  2. Restart the stack's Prometheus, or reload it (POST /-/reload)"
echo "  3. Verify Prometheus loaded the alerts: http://localhost:9090/alerts"
echo ""
