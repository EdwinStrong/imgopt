# syntax=docker/dockerfile:1
FROM node:22-alpine

WORKDIR /app
COPY docker/local/edge/server.mjs docker/local/edge/lib.mjs ./
COPY infra/modules/edge/router.js infra/modules/edge/files.js ./

EXPOSE 8080
USER node
CMD ["node", "server.mjs"]
