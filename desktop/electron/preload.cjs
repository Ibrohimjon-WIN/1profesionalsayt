const { contextBridge } = require("electron");

const BACKEND_HOST = process.env.ARGON_HOST || "127.0.0.1";
const BACKEND_PORT = process.env.ARGON_PORT || "8765";

contextBridge.exposeInMainWorld("argonDesktop", {
  backendUrl: `http://${BACKEND_HOST}:${BACKEND_PORT}`,
  platform: process.platform,
});
