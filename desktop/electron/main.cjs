const { app, BrowserWindow, dialog } = require("electron");
const { execFileSync, spawn } = require("child_process");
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
    // Portable build stores data beside the .exe; NSIS-installed build preserves data in userData
    if (process.env.PORTABLE_EXECUTABLE_DIR) {
      const portableData = path.join(process.env.PORTABLE_EXECUTABLE_DIR, "argon-data");
      try {
        fs.mkdirSync(portableData, { recursive: true });
        return portableData;
      } catch {
        // fallback below
      }
    }
    const userDataDir = path.join(app.getPath("userData"), "argon-data");
    fs.mkdirSync(userDataDir, { recursive: true });
    return userDataDir;
  }
  return path.join(rootDir, "data");
}

function findPythonExecutable(rootDir) {
  const isWin = process.platform === "win32";
  const localApp = process.env.LOCALAPPDATA || "";
  const candidates = [
    path.join(rootDir, "backend", ".venv", isWin ? "Scripts" : "bin", isWin ? "python.exe" : "python"),
    path.join(rootDir, "python-portable", isWin ? "python.exe" : "bin/python3"),
    isWin ? path.join(localApp, "Programs", "Python", "Python312", "python.exe") : "",
    isWin ? path.join(localApp, "Programs", "Python", "Python311", "python.exe") : "",
    isWin ? "python" : "python3",
  ].filter(Boolean);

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
    ARGON_ENV: "desktop",
  };

  backendProcess = spawn(pythonExe, [backendMain], {
    cwd: path.join(rootDir, "backend"),
    env,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });

  backendProcess.stdout.on("data", (d) => process.stdout.write(`[backend] ${d}`));
  backendProcess.stderr.on("data", (d) => process.stderr.write(`[backend] ${d}`));
}

function stopBackend() {
  if (!backendProcess || backendProcess.killed) return;
  const pid = backendProcess.pid;
  try {
    if (process.platform === "win32" && pid) {
      execFileSync("taskkill", ["/pid", String(pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      backendProcess.kill("SIGTERM");
    }
  } catch {
    try {
      backendProcess.kill();
    } catch {
      // already exited
    }
  }
  backendProcess = null;
}

async function createWindow(rootDir) {
  mainWindow = new BrowserWindow({
    width: 1320,
    height: 860,
    minWidth: 380,
    minHeight: 560,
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
    await mainWindow.loadURL(BACKEND_URL);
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
    stopBackend();
    dialog.showErrorBox(
      "ARGON AGENT Startup Error",
      `${err.message}\n\nEnsure Python 3.11+ and backend dependencies are installed (run scripts/install.bat).`
    );
    app.quit();
  }
});

app.on("window-all-closed", () => {
  stopBackend();
  if (process.platform !== "darwin") {
    app.quit();
  }
});

app.on("before-quit", () => {
  stopBackend();
});
