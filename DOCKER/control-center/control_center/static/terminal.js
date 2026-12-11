"use strict";

let sshSocket = null;
let sshConnected = false;
let sshTerminal;
const sshEncoder = new TextEncoder();

function showTerminalStatus(message, failed = false) {
    byId("terminal-status").className = failed ? "error-text" : "muted";
    byId("terminal-status").textContent = message;
}

function configureTerminal() {
    const display = byId("terminal-display");
    const terminal = new Terminal({
        cursorBlink: true,
        disableStdin: true,
        fontFamily: "ui-monospace, monospace",
        fontSize: 14,
        scrollback: 2000,
        theme: { background: "#10202b", foreground: "#e5edf3", cursor: "#a7e4dc" },
    });
    const fit = new FitAddon.FitAddon();
    terminal.loadAddon(fit);
    terminal.open(display);
    fit.fit();

    new ResizeObserver(() => {
        if (!byId("terminal").hidden) fit.fit();
    }).observe(display);
    terminal.onData((data) => {
        if (!sshConnected || sshSocket?.readyState !== WebSocket.OPEN) return;
        const bytes = sshEncoder.encode(data);
        for (let offset = 0; offset < bytes.length; offset += 4096) {
            sshSocket.send(bytes.subarray(offset, offset + 4096));
        }
    });
    terminal.onResize(({ cols, rows }) => {
        if (sshConnected && sshSocket?.readyState === WebSocket.OPEN) {
            sshSocket.send(JSON.stringify({ cols, rows }));
        }
    });
    return terminal;
}

byId("terminal-saved-host").addEventListener("change", (event) => fillSavedComputer(event.target, "terminal-"));
if (byId("terminal-saved-host").value) fillSavedComputer(byId("terminal-saved-host"), "terminal-");

byId("open-terminal").addEventListener("click", () => {
    const report = hostReports.get(byId("recent-host").value);
    if (!sshSocket && report) {
        const picker = byId("terminal-saved-host");
        picker.value = report.connection.saved_host ? "file|" + report.connection.saved_host
            : ["recent", report.address, report.port, report.username].join("|");
        fillSavedComputer(picker, "terminal-");
        if (!picker.value) {
            byId("terminal-address").value = report.address;
            byId("terminal-port").value = report.port;
            byId("terminal-username").value = report.connection.username;
        }
    }
    selectPanel("terminal");
});

byId("terminal-form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (sshSocket) return;
    if (typeof Terminal !== "function" || typeof FitAddon !== "object") {
        showTerminalStatus("The terminal could not load. Check the Control Center image and refresh.", true);
        return;
    }

    sshTerminal ??= configureTerminal();
    sshTerminal.reset();
    sshTerminal.options.disableStdin = true;
    const settings = {
        saved_host: byId("terminal-saved-host").selectedOptions[0].dataset.savedHost ?? "",
        address: byId("terminal-address").value.trim(),
        port: Number(byId("terminal-port").value),
        username: byId("terminal-username").value.trim(),
        password: byId("terminal-password").value || null,
    };
    byId("terminal-password").value = "";
    byId("terminal-fields").disabled = true;
    byId("terminal-connect").disabled = true;
    byId("terminal-disconnect").disabled = false;
    showTerminalStatus("Connecting over SSH…");

    const socket = new WebSocket(`ws://${window.location.host}/api/terminal`);
    sshSocket = socket;
    socket.binaryType = "arraybuffer";
    let failed = false;
    let closing = false;
    byId("terminal-disconnect").onclick = () => {
        closing = true;
        byId("terminal-disconnect").disabled = true;
        socket.close();
    };
    socket.addEventListener("open", () => {
        socket.send(JSON.stringify({ ...settings, cols: sshTerminal.cols, rows: sshTerminal.rows }));
        settings.password = null;
    }, { once: true });
    socket.addEventListener("message", (event) => {
        if (event.data instanceof ArrayBuffer) {
            sshTerminal.write(new Uint8Array(event.data));
            return;
        }
        const message = JSON.parse(event.data);
        if (message.state === "connected") {
            sshConnected = true;
            sshTerminal.options.disableStdin = false;
            showTerminalStatus(`Connected to ${settings.username}@${settings.address}`);
            if (!byId("terminal").hidden) sshTerminal.focus();
        } else if (message.state === "error") {
            failed = true;
            showTerminalStatus(message.message, true);
        }
    });
    socket.addEventListener("error", () => {
        if (closing) return;
        failed = true;
        showTerminalStatus("The terminal connection failed.", true);
    });
    socket.addEventListener("close", () => {
        settings.password = null;
        sshSocket = null;
        sshConnected = false;
        sshTerminal.options.disableStdin = true;
        byId("terminal-fields").disabled = false;
        byId("terminal-connect").disabled = false;
        byId("terminal-disconnect").disabled = true;
        byId("terminal-disconnect").onclick = null;
        if (!failed) showTerminalStatus("Disconnected");
    });
});
