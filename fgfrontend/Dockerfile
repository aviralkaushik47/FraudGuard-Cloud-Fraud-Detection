# Node-served frontend — static HTML/CSS/JS served by a tiny Node server.
# Built and run as its own individual container (no docker-compose).
FROM node:20-alpine
WORKDIR /app

# no runtime dependencies, but keep the install step so the pattern matches the
# other services and stays ready if a dependency is ever added.
COPY package*.json ./
RUN npm install --omit=dev

COPY . .

EXPOSE 8080

# server.js serves ./public on 0.0.0.0:8080.
CMD ["node", "server.js"]
