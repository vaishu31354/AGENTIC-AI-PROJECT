FROM python:3.12-slim

# Install LaTeX (PDF generation) and Node.js + Chromium (Puppeteer auto-apply)
RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-latex-base \
    texlive-latex-extra \
    texlive-fonts-recommended \
    nodejs \
    npm \
    chromium \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Use the system Chromium instead of Puppeteer's bundled download
ENV PUPPETEER_SKIP_DOWNLOAD=true
ENV PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium

# Set working directory
WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Puppeteer auto-apply dependencies
COPY autoapply/package.json autoapply/
RUN cd autoapply && npm install --omit=dev

# Copy application code
COPY . .

# Create output directory
RUN mkdir -p /app/output

# Cloud Run uses PORT env var (default 8080)
ENV PORT=8080

# Run the bot
CMD ["python", "main.py"]
