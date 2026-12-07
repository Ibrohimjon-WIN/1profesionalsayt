const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const path = require("path");

const BACKEND_PORT = Number(process.env.ARGON_PORT || 8765);
const BACKEND_HOST = process.env.ARGON_HOST || "127.0.0.1";
const BACKEND_URL = `http://${BACKEND_HOST}:${BACKEND_PORT}`;
const IS_DEV = process.env.ARGON_DEV === "1";

let backendProcess = null;
let mainWindow = null;

function resolveProjectRoot() {
  if (app.isPackaged) {
    return process.resourcesPath;
  }
  return path.resolve(__dirname, "..", "..");
}

function resolveDataDir(rootDir) {
  if (app.isPackaged) {
    // Portable data sits alongside the portable executable when possible, else userData
    const exeDir = process.env.PORTABLE_EXECUTABLE_DIR || path.dirname(app.getPath("exe"));
    const portableData = path.join(exeDir, "argon-data");
    try {
      fs.mkdirSync(portableData, { recursive: true });
      return portableData;
    } catch {
      return path.join(app.getPath("userData"), "argon-data");
    }
  }
  return path.join(rootDir, "data");
}

function findPythonExecutable(rootDir) {
  const isWin = process.platform === "win32";
  const candidates = [
    path.join(rootDir, "backend", ".venv", isWin ? "Scripts" : "bin", isWin ? "python.exe" : "python"),
    path.join(rootDir, "python-portable", isWin ? "python.exe" : "bin/python3"),
    isWin ? "python" : "python3",
  ];

  for (const candidate of candidates) {
    if (candidate === "python" || candidate === "python3") {
      return candidate;
    }
    if (fs.existsSync(candidate)) {
      return candidate;
    }
  }
  return isWin ? "python" : "python3";
}

function checkHealthOnce() {
  return new Promise((resolve) => {
    const req = http.get(`${BACKEND_URL}/api/health`, (res) => {
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.setTimeout(800, () => {
      req.destroy();
      resolve(false);
    });
  });
}

function waitForBackend(timeoutMs = 25000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const check = () => {
      const req = http.get(`${BACKEND_URL}/api/health`, (res) => {
        if (res.statusCode === 200) {
          resolve(true);
        } else if (Date.now() - started > timeoutMs) {
          reject(new Error(`Backend returned status ${res.statusCode}`));
        } else {
          setTimeout(check, 400);
        }
      });
      req.on("error", () => {
        if (Date.now() - started > timeoutMs) {
          reject(new Error("Timed out waiting for ARGON AGENT Python backend."));
        } else {
          setTimeout(check, 400);
        }
      });
    };
    check();
  });
}

function startBackend(rootDir) {
  const pythonExe = findPythonExecutable(rootDir);
  const backendMain = path.join(rootDir, "backend", "main.py");
  const dataDir = resolveDataDir(rootDir);

  if (!fs.existsSync(backendMain)) {
    throw new Error(`Backend entrypoint not found at ${backendMain}`);
  }

  const env = {
    ...process.env,
    ARGON_ROOT_DIR: rootDir,
    ARGON_DATA_DIR: dataDir,
    ARGON_HOST: BACKEND_HOST,
    ARGON_PORT: String(BACKEND_PORT),
  };

  backendProcess = spawn(pythonExe, [backendMain], {
    cwd: path.join(rootDir, "backend"),
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });

  backendProcess.stdout.on("data", (d) => process.stdout.write(`[backend] ${d}`));
  backendProcess.stderr.on("data", (d) => process.stderr.write(`[backend] ${d}`));
}

async function createWindow(rootDir) {
  mainWindow = new BrowserWindow({
    width: 1320,
    height: 860,
    minWidth: 960,
    minHeight: 640,
    backgroundColor: "#111315",
    title: "ARGON AGENT",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  if (IS_DEV) {
    await mainWindow.loadURL("http://localhost:5173");
  } else {
    const distIndex = path.join(rootDir, "frontend", "dist", "index.html");
    if (fs.existsSync(distIndex)) {
      await mainWindow.loadURL(BACKEND_URL);
    } else {
      await mainWindow.loadURL(BACKEND_URL);
    }
  }

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  const rootDir = resolveProjectRoot();
  try {
    const alreadyRunning = await checkHealthOnce();
    if (!alreadyRunning) {
      startBackend(rootDir);
      await waitForBackend();
    }
    await createWindow(rootDir);
  } catch (err) {
    dialog.showErrorBox(
      "ARGON AGENT Startup Error",
      `${err.message}\n\nEnsure Python 3.11+ and backend dependencies are installed (run scripts/install.bat).`
    );
    app.quit();
  }
});

app.on("window-all-closed", () => {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
});
