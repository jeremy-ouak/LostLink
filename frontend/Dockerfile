FROM node:24-bookworm-slim
WORKDIR /app
RUN chown node:node /app
USER node
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html vite.config.js smoke.mjs ./
COPY src/ ./src/
COPY tests/ ./tests/
RUN npm test && npm run build
ENV BACKEND_ORIGIN=http://backend:8000
EXPOSE 5173
CMD ["npm", "run", "dev"]