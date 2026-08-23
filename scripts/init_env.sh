#!/bin/bash

# Initialize environment for the Call Analyzer application
# This script sets up the required directories and permissions

set -e

# Colors for output
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${YELLOW}Initializing Call Analyzer environment...${NC}"

# Base directories
# Local runs default to backend/data (see DATA_DIR in backend/main.py)
BASE_DIR=$(pwd)
DATA_DIR="${BASE_DIR}/backend/data"

# Create required directories
echo -e "${GREEN}Creating directories...${NC}"

# Main data directories
mkdir -p "${DATA_DIR}/uploads"
mkdir -p "${DATA_DIR}/indices"
mkdir -p "${DATA_DIR}/models"
mkdir -p "${DATA_DIR}/huggingface"
mkdir -p "${DATA_DIR}/pyannote/cache"

# Audio processing directories
mkdir -p "${DATA_DIR}/audio_processing"
mkdir -p "${DATA_DIR}/transcriptions"

# Speaker management directories
mkdir -p "${DATA_DIR}/speakers/embeddings"
mkdir -p "${DATA_DIR}/speakers/metadata"

# Set permissions (adjust as needed for your setup)
echo -e "${GREEN}Setting permissions...${NC}
"
chmod -R 755 "${DATA_DIR}"  # Read/execute for all, write for owner

# Create a default .env file if it doesn't exist
if [ ! -f "${BASE_DIR}/.env" ]; then
    echo -e "${YELLOW}Creating default .env file...${NC}"
    cp "${BASE_DIR}/.env.example" "${BASE_DIR}/.env"
    echo -e "${GREEN}Please edit the .env file with your configuration.${NC}"
else
    echo -e "${GREEN}.env file already exists.${NC}"
fi

echo -e "\n${GREEN}Environment setup complete!${NC}"
echo -e "Next steps:"
echo -e "1. Edit the .env file with your configuration"
echo -e "2. Run 'docker-compose up -d' to start the services"
echo -e "3. Access the application at http://localhost:3000"
