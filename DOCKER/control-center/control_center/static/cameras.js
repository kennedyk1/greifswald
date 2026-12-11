"use strict";

const cameraFields = {
    streams: [
        ["color", "Color", true], ["depth", "Depth", true],
        ["infra1", "Infrared 1", false], ["infra2", "Infrared 2", false],
        ["gyro", "Gyroscope", false], ["accel", "Accelerometer", false],
    ],
    features: [
        ["align_depth", "Align depth to color", false], ["pointcloud", "Point cloud", false],
        ["sync", "Frame sync", true], ["rgbd", "RGBD", false], ["emitter_enabled", "IR emitter", true],
    ],
};
let cameraCheck = 0;
let cameraApplyPending = false;

function showCameraStatus(message, failed = false) {
    byId("camera-status").className = failed ? "hint error-text" : "hint";
    byId("camera-status").textContent = message;
}

function showCameraConfiguration(report) {
    cameraCheck++;
    byId("realsense-form").hidden = true;
    byId("camera-topics").hidden = true;
    const available = report.inventory.realsense?.devices?.length || report.realsense_settings?.length;
    const canApply = report.checks.some((check) => check.name === "Docker Compose" && check.status === "ok");
    byId("configure-realsense").hidden = !(available && canApply);
}

function cameraCheckbox(name, caption, checked) {
    const field = element("input");
    field.type = "checkbox";
    field.name = name;
    field.checked = Boolean(checked);
    const label = element("label", "", "choice");
    label.append(field, document.createTextNode(caption));
    return label;
}

byId("configure-realsense").addEventListener("click", () => {
    const report = hostReports.get(byId("recent-host").value);
    const saved = new Map((report.realsense_settings ?? []).map((camera) => [camera.serial, camera]));
    const detected = new Map((report.inventory.realsense?.devices ?? []).map((camera) => [camera.serial, camera]));
    const cards = [];
    for (const serial of new Set([...detected.keys(), ...saved.keys()])) {
        const options = saved.get(serial);
        const defaultName = `camera_${serial}`;
        const card = element("fieldset", "", "camera-settings");
        card.dataset.serial = serial;
        const prefix = element("p", "", "hint");
        const topicPath = element("code");
        prefix.append(topicPath);
        const name = element("input");
        name.id = `camera-name-${serial}`;
        name.name = "camera_name";
        name.maxLength = 64;
        name.pattern = "[A-Za-z_][A-Za-z0-9_]*";
        name.title = "Start with a letter or underscore, then use letters, numbers, or underscores.";
        name.value = options?.camera_name || defaultName;
        const updatePath = () => { topicPath.textContent = `/cameras/${name.value.trim() || defaultName}/`; };
        updatePath();
        name.addEventListener("input", updatePath);
        const nameLabel = element("label", "Camera name");
        nameLabel.htmlFor = name.id;
        card.append(
            element("legend", detected.get(serial)?.name ?? "RealSense · not detected"),
            element("span", serial, "muted"),
            nameLabel,
            name,
            prefix,
            cameraCheckbox("enabled", "Use this camera", options?.enabled ?? true),
        );
        for (const [group, flags] of Object.entries(cameraFields)) {
            const fields = element("div", "", "camera-flags");
            for (const [name, label, fallback] of flags) {
                fields.append(cameraCheckbox(name, label, options?.[group]?.[name] ?? fallback));
            }
            card.append(element("h4", group === "streams" ? "Streams" : "Features"), fields);
        }
        cards.push(card);
    }
    byId("camera-settings").replaceChildren(...cards);
    byId("camera-target").textContent = `${report.address} · SSH port ${report.port}`;
    byId("realsense-form").hidden = false;
    showCameraStatus("");
    byId("realsense-form").scrollIntoView({ block: "nearest" });
});

async function checkCameraTopics(prefixes, translated, check) {
    for (let attempt = 0; attempt < 8 && check === cameraCheck; attempt++) {
        try {
            const topics = await request("/api/topics");
            if (check !== cameraCheck) return;
            const discovered = prefixes.filter((prefix) => topics.some((topic) =>
                topic.publishers > 0 && topic.name.startsWith(prefix)
            )).length;
            if (discovered === prefixes.length) {
                showCameraStatus(`RealSense topics are visible for ${discovered} camera(s). Select them in Topics & recording.`);
                return;
            }
            showCameraStatus(`Publisher started. Waiting for ROS topics from ${prefixes.length - discovered} camera(s)…`);
        } catch (error) {
            if (check !== cameraCheck) return;
            showCameraStatus(error.message, true);
        }
        await new Promise((resolve) => setTimeout(resolve, 1500));
    }
    if (check === cameraCheck) {
        const detail = translated
            ? "SSH reaches the sensor through address translation. Check bidirectional ROS 2 UDP or use a recorder on the sensor's LAN."
            : "Check the publisher logs and the ROS 2 network.";
        showCameraStatus("The expected camera topics are not all visible yet. " + detail, true);
    }
}

byId("realsense-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (cameraApplyPending) return;
    const report = hostReports.get(byId("recent-host").value);
    const cameras = Array.from(byId("camera-settings").children, (card) => {
        const checked = (name) => card.querySelector(`[name="${name}"]`).checked;
        const camera = {
            serial: card.dataset.serial,
            camera_name: card.querySelector('[name="camera_name"]').value.trim() || null,
            enabled: checked("enabled"),
        };
        for (const [group, flags] of Object.entries(cameraFields)) {
            camera[group] = Object.fromEntries(flags.map(([name]) => [name, checked(name)]));
        }
        camera.features.emitter_enabled = Number(camera.features.emitter_enabled);
        return camera;
    });
    for (const { serial, streams, features } of cameras.filter((camera) => camera.enabled)) {
        let error = "";
        if (!Object.values(streams).some(Boolean)) error = "select at least one stream";
        else if (features.pointcloud && !streams.depth) error = "enable depth for the point cloud";
        else if ((features.align_depth || features.rgbd) && !(streams.color && streams.depth)) error = "enable color and depth for alignment or RGBD";
        else if (features.rgbd && !(features.align_depth && features.sync)) error = "enable alignment and synchronization for RGBD";
        if (error) {
            showCameraStatus(`${serial} · ${error}.`, true);
            return;
        }
    }
    const check = ++cameraCheck;
    byId("camera-topics").hidden = true;
    cameraApplyPending = byId("apply-camera-settings").disabled = true;
    showCameraStatus("Applying the camera settings over SSH…");
    try {
        const result = await request("/api/realsense/apply", {
            ...report.connection, address: report.address, port: report.port, cameras,
        });
        report.realsense_settings = cameras;
        if (check !== cameraCheck) return;
        byId("camera-topics").hidden = !result.running;
        if (result.running) {
            showCameraStatus("Publisher started. Checking for ROS topics…");
            checkCameraTopics(result.topic_prefixes, result.ssh_source_translated, check);
        } else {
            showCameraStatus("RealSense publication stopped.");
        }
    } catch (error) {
        if (check === cameraCheck) showCameraStatus(error.message, true);
    } finally {
        cameraApplyPending = byId("apply-camera-settings").disabled = false;
    }
});

byId("camera-topics").addEventListener("click", () => selectPanel("recording"));
