FROM node:24-alpine
WORKDIR /app
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web/ ./
EXPOSE 5200
CMD ["npm", "run", "dev"]
