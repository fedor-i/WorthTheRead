# The MCP server over stdio, built from this checkout:
#   docker build -t worth-your-read . && docker run -i --rm -e ANTHROPIC_API_KEY worth-your-read
# The judge uses the MCP client's own model when the client supports sampling, so
# a key is optional.
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
ENTRYPOINT ["worth-your-read"]
