# Compatibility pilot image; dependencies are recorded at build time.
# This is not claimed to be the original SWE-Gym image.
FROM python:3.9-slim
RUN apt-get update && apt-get install -y --no-install-recommends git gcc g++ make && rm -rf /var/lib/apt/lists/*
WORKDIR /testbed
RUN git init && git remote add origin https://github.com/python/mypy.git && git fetch --depth 1 origin 1567e36165b00d532f232cb3d33d1faf04aaf63d && git checkout --detach FETCH_HEAD && git submodule update --init --recursive
RUN python -m pip install --no-cache-dir 'types-typing-extensions==3.7.2' && python -m pip install --no-cache-dir -e . && python -m pip install --no-cache-dir 'pytest>=6.1,<6.2' 'pytest-xdist>=1.34,<2' 'typed_ast>=1.4,<1.5' psutil && python -m pip freeze > /opt/pilot-requirements.freeze
RUN mkdir -p /workspace && ln -s /testbed /workspace/python__mypy__0.820 && ln -s /testbed /repo && useradd --uid 1000 --create-home pilot && chown -R pilot:pilot /testbed
COPY editor.py /opt/pilot-editor.py
COPY reproduce_error.py /testbed/reproduce_error.py
RUN chown pilot:pilot /testbed/reproduce_error.py
USER pilot
ENV PYTHONPATH=/testbed PYTHONDONTWRITEBYTECODE=1
WORKDIR /testbed
CMD ["sleep", "infinity"]
