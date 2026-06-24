# Use official Python 3.12 slim image as base
# "slim" = smaller size, only what Python needs
FROM python:3.12-slim

# Set working directory inside the container
WORKDIR /app

# Copy requirements first (Docker caches this layer —
# if requirements don't change, it won't reinstall packages on rebuild)
COPY requirements.txt .

# Install Python packages
RUN pip install --no-cache-dir -r requirements.txt

# Copy all source code into the container
COPY src/ ./src/
COPY notebooks/ ./notebooks/

# Create the folders the pipeline expects
RUN mkdir -p data/raw data/processed reports/figures

# Default command when someone runs the container
CMD ["python", "src/pipeline.py"]
