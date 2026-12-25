FROM python:3.13-slim
WORKDIR /app
# X, GL and session libraries are what Blender links against; nothing is displayed.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core libegl1 libgl1 libglib2.0-0 libice6 libsm6 libx11-6 libxext6 libxfixes3 libxi6 libxkbcommon0 libxrender1 libxxf86vm1 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-render.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-render.txt
COPY tools ./tools
# Intel and AMD machines use the pinned Blender from PyPI. There is none for ARM (Apple Silicon Macs, ARM
# servers), so those get the distribution's Blender: the same pictures, on the processor only.
RUN if [ "$(uname -m)" = x86_64 ]; then \
      sed 's/\r$//' tools/blender > /usr/local/bin/blender && chmod 755 /usr/local/bin/blender; \
    else \
      apt-get update && apt-get install -y --no-install-recommends blender python3-numpy && rm -rf /var/lib/apt/lists/*; \
    fi && blender --version
COPY app ./app
COPY tests ./tests
EXPOSE 8001
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
