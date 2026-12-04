# 前端镜像：Vite dev server（演示录制用，保留 HMR 方便临时改字）
FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json* ./
RUN npm install

COPY . .

EXPOSE 1277

CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
