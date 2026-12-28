FROM node:22-slim
WORKDIR /app
COPY . .
ENV NODE_ENV=production DATA_DIR=/data
RUN mkdir -p /data && chown node /data
USER node
EXPOSE 3000
CMD ["node", "--no-warnings", "server.js"]
