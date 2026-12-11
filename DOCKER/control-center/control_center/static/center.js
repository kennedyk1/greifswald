"use strict";

const byId = (id) => document.getElementById(id);
const hostReports = new Map();

function element(tag, value, className = "") {
    const node = document.createElement(tag);
    if (value) node.textContent = value;
    if (className) node.className = className;
    return node;
}

async function request(path, body) {
    const options = body === undefined ? {} : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    };
    const response = await fetch(path, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail ?? "The request failed.");
    return data;
}

function renderChecks(checks) {
    byId("checks").replaceChildren(...checks.map((check) => {
        const row = element("div", "", "check");
        const label = { ok: "Passed", warning: "Attention", error: "Failed" }[check.status];
        row.append(element("strong", check.name), element("span", label, "state " + check.status));
        row.append(element("p", check.detail));
        return row;
    }));
}

function describeDevice(family, device) {
    if (family === "realsense") {
        return [device.name, device.serial, device.firmware].filter(Boolean).join(" · ");
    }
    if (family === "awinda") {
        const battery = device.battery_percent == null ? "" : device.battery_percent + "% battery";
        const orientation = device.euler_deg ?? device.quaternion;
        const angles = orientation ? "orientation " + JSON.stringify(orientation) : "";
        return [device.tag, device.id ?? device.suffix, battery, angles].filter(Boolean).join(" · ");
    }
    return [device.side, "ID " + device.id, device.paired_state].filter(Boolean).join(" · ");
}

function renderInventory(inventory) {
    const names = { realsense: "Intel RealSense", awinda: "Xsens MTw Awinda", manus: "MANUS Metagloves" };
    const rows = Object.entries(inventory).map(([family, report]) => {
        const section = element("section", "", "family");
        const total = report.count == null ? "Unavailable" : String(report.count) + " detected";
        section.append(element("h4", names[family] + " · " + total));
        if (report.detail) section.append(element("p", report.detail, "muted"));
        if (report.receiver === false) section.append(element("p", "Awinda receiver was not detected."));
        const devices = element("ul");
        for (const device of report.devices ?? []) devices.append(element("li", describeDevice(family, device)));
        if (devices.childNodes.length) section.append(devices);
        if (family === "awinda" && report.data?.missing_enabled?.length) {
            section.append(element("p", "Enabled MTws missing: " + report.data.missing_enabled.join(", "), "notice"));
        }
        if (family === "manus" && report.data?.landscape_received) {
            const sticks = report.data.dongles?.length ?? 0;
            const license = report.data.license?.integrated ? "valid" : "not confirmed";
            section.append(element("p", "SDK-visible dongles: " + sticks + " · Integrated entitlement: " + license));
        }
        return section;
    });
    byId("inventory").replaceChildren(...rows);
}

function showHostReport(report) {
    byId("host-status").className = "muted";
    byId("host-status").textContent = report.address + " · SSH port " + report.port;
    byId("open-terminal").hidden = !report.checks.some((check) => check.name === "SSH" && check.status === "ok");
    renderChecks(report.checks);
    renderInventory(report.inventory);
    showCameraConfiguration(report);
}

byId("recent-host").addEventListener("change", (event) => {
    showHostReport(hostReports.get(event.target.value));
});

function fillSavedComputer(picker, prefix = "") {
    const selected = picker.selectedOptions?.[0];
    for (const [field, key] of [["address", "address"], ["port", "port"], ["username", "user"]]) {
        byId(prefix + field).value = selected?.dataset[key] ?? (field === "port" ? "22" : "");
        byId(prefix + field).readOnly = Boolean(selected?.value);
    }
    byId(prefix + "password").value = "";
}

function addSessionComputer(picker, report) {
    const { address, port, username } = report;
    const value = ["recent", address, port, username].join("|");
    if (!Array.from(picker.options).some((option) => option.value === value)) {
        const option = element("option", username + "@" + address + " · port " + port);
        option.value = value;
        Object.assign(option.dataset, { address, port, user: username });
        picker.querySelector("optgroup").prepend(option);
    }
}

byId("saved-host").addEventListener("change", (event) => fillSavedComputer(event.target));
if (byId("saved-host").value) fillSavedComputer(byId("saved-host"));

byId("host-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const password = byId("password").value || null;
    byId("password").value = "";
    const payload = {
        saved_host: byId("saved-host").selectedOptions[0].dataset.savedHost ?? "",
        address: byId("address").value.trim(),
        port: Number(byId("port").value),
        username: byId("username").value.trim(),
        password,
        install: byId("install").checked,
        scan: byId("scan").checked,
    };
    const status = byId("host-status");
    byId("checks").replaceChildren();
    byId("inventory").replaceChildren();
    byId("open-terminal").hidden = true;
    byId("configure-realsense").hidden = true;
    byId("realsense-form").hidden = true;
    byId("connect").disabled = true;
    status.className = "muted";
    status.textContent = "Checking node…";
    try {
        const report = await request("/api/hosts/check", payload);
        const key = JSON.stringify([report.address, report.port, report.username]);
        if (report.checks.some((check) => check.name === "SSH" && check.status === "ok")) {
            addSessionComputer(byId("saved-host"), report);
            addSessionComputer(byId("terminal-saved-host"), report);
        }
        if (!hostReports.has(key)) {
            const option = element("option", report.username + "@" + report.address + " · port " + report.port);
            option.value = key;
            byId("recent-host").append(option);
        }
        hostReports.set(key, {
            ...report,
            connection: { saved_host: payload.saved_host, username: report.username },
        });
        byId("recent-host").value = key;
        byId("report-picker").hidden = false;
        showHostReport(hostReports.get(key));
    } catch (error) {
        status.className = "error-text";
        status.textContent = error.message;
    } finally {
        byId("connect").disabled = false;
    }
});

async function refreshTopics() {
    const list = byId("topic-list");
    byId("refresh-topics").disabled = true;
    try {
        const topics = await request("/api/topics");
        const selected = new Set(checkedTopics());
        const expanded = new Set(Array.from(list.querySelectorAll("details[open]"), (group) => group.dataset.prefix));
        const groups = new Map();
        const rows = [];
        for (const topic of topics) {
            if (["/rosout", "/parameter_events"].includes(topic.name)) continue;
            const prefix = topic.name.match(/^\/cameras\/[^/]+\//)?.[0]
                ?? topic.name.match(/^\/[^/]+\//)?.[0] ?? "";
            const checkbox = element("input");
            checkbox.type = "checkbox";
            checkbox.value = topic.name;
            checkbox.checked = selected.has(topic.name);
            const text = element("span", topic.name.slice(prefix.length));
            text.append(element("small", topic.types.join(", ") + " · publishers: " + topic.publishers));
            const label = element("label", "", "choice");
            label.title = topic.name;
            label.append(checkbox, text);
            if (!prefix) {
                rows.push(label);
                continue;
            }
            if (!groups.has(prefix)) {
                const group = element("details", "", "topic-group");
                group.dataset.prefix = prefix;
                group.open = expanded.has(prefix);
                group.append(element("summary", prefix));
                groups.set(prefix, group);
                rows.push(group);
            }
            groups.get(prefix).append(label);
        }
        list.replaceChildren(...rows);
        if (!rows.length) list.textContent = "No sensor publishers found in this domain.";
    } catch (error) {
        list.textContent = error.message;
    } finally {
        byId("refresh-topics").disabled = false;
    }
}

function checkedTopics() {
    return Array.from(document.querySelectorAll("#topic-list input:checked"), (field) => field.value);
}

let recordingPaths = {};

function showRecordingPath(target, paths, subfolder = "") {
    target.replaceChildren();
    if (paths?.container) {
        const path = (base) => subfolder ? base.replace(/\/$/, "") + "/" + subfolder : base;
        if (paths.host) target.append("On this computer ", element("code", path(paths.host)), element("br"));
        target.append("In the container ", element("code", path(paths.container)));
    }
    target.hidden = !paths?.container;
}

function updateDestination() {
    const folder = byId("destination").value.trim();
    const valid = /^[A-Za-z0-9_-]+(?:\/[A-Za-z0-9_-]+)*$/.test(folder);
    showRecordingPath(byId("destination-path"), recordingPaths, valid ? folder : "");
}

async function recordingStatus() {
    try {
        const status = await request("/api/recording");
        const active = ["preflight", "recording"].includes(status.state);
        byId("stop").disabled = !active;
        const label = {
            idle: "Idle", preflight: "Checking selected topics", recording: "Recording",
            stopping: "Stopping", complete: "Recording saved", cancelled: "Recording cancelled before a bag was created",
            failed: "Session ended with an error",
        }[status.state];
        const busy = active || status.state === "stopping";
        byId("start").disabled = busy || !status.configured_directory;
        byId("destination").disabled = busy;
        byId("record-state").textContent = label + (active ? " · " + status.elapsed + " s" : "");
        recordingPaths = status.configured_directory ?? {};
        updateDestination();
        showRecordingPath(byId("session-path"), status.session_directory);
        const details = [status.configuration_error, status.failure, status.log].filter(Boolean);
        byId("record-log").textContent = details.join("\n");
    } catch (error) {
        byId("record-state").textContent = error.message;
    }
}

byId("refresh-topics").addEventListener("click", refreshTopics);
byId("destination").addEventListener("input", updateDestination);
byId("record-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const topics = checkedTopics();
    const output = byId("record-message");
    if (!topics.length) {
        output.textContent = "Select at least one topic.";
        return;
    }
    try {
        await request("/api/recording/start", {
            topics,
            destination: byId("destination").value.trim(),
            allow_partial: byId("allow-partial").checked,
        });
        output.textContent = "";
        await recordingStatus();
    } catch (error) {
        output.textContent = error.message;
    }
});
byId("stop").addEventListener("click", async () => {
    try {
        await request("/api/recording/stop", {});
        await recordingStatus();
    } catch (error) {
        byId("record-message").textContent = error.message;
    }
});

function selectPanel(panel) {
    for (const item of document.querySelectorAll(".tab")) {
        const active = item.dataset.panel === panel;
        item.classList.toggle("selected", active);
        item.setAttribute("aria-pressed", String(active));
        byId(item.dataset.panel).hidden = !active;
    }
    if (panel === "recording") {
        refreshTopics();
        recordingStatus();
    }
}

for (const tab of document.querySelectorAll(".tab")) {
    tab.addEventListener("click", () => selectPanel(tab.dataset.panel));
}
setInterval(() => {
    if (!byId("recording").hidden) recordingStatus();
}, 1800);
