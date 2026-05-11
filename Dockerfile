FROM python:3.11-slim

WORKDIR /app

# Install system dependencies (requests ssl certificates)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application
COPY rocketreach_mcp.py .

# Create non-root user
RUN useradd -m -u 1000 mcpuser && chown -R mcpuser:mcpuser /app
USER mcpuser

# Run the MCP server
ENTRYPOINT ["python", "-u", "rocketreach_mcp.py"]