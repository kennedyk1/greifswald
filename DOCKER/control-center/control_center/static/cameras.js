"use strict";

const cameraFields = {
    streams: [
        ["color", "Color", true], ["depth", "Depth", true],
        ["infra1", "Infrared 1", false], ["infra2", "Infrared 2", false],
        ["gyro", "Gyroscope", false], ["accel", "Accelerometer", false],
    ],
    features: [
        ["align_depth", "Align depth to color", true], ["pointcloud", "Point cloud", true],
        ["sync", "Frame sync", true], ["rgbd", "RGBD", false], ["emitter_enabled", "IR emitter", true],
    ],
};
const videoProfileFields = [
    ["color", "Color profile", ["color"]],
    ["depth", "Depth profile", ["depth"]],
    ["infra", "Infrared profile", ["infra1", "infra2"]],
];
const stationVideoProfile = "640x480x30";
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

function profileLabel(profile) {
    const [width, height, fps] = profile.split("x");
    if (profile === "0x0x0") return "Automatic (saved)";
    return fps ? `${width} × ${height} @ ${fps} FPS` : profile;
}

function cameraVideoProfiles(card, device, saved) {
    const profiles = device?.video_profiles ?? {};
    if (!Object.keys(profiles).length) {
        return element("p", "Video profiles unavailable. Check this computer again with the camera connected.", "hint");
    }

    const panel = element("div", "", "camera-profiles");
    const cameraEnabled = card.querySelector('[name="enabled"]');
    for (const [key, title, streams] of videoProfileFields) {
        const row = element("div");
        const field = element("select");
        const caption = element("label", title);
        const initial = (saved?.[key] ?? stationVideoProfile).replace(/\s/g, "").replace(/[X,]/g, "x");
        field.dataset.profile = key;
        field.dataset.initial = initial;
        field.id = `camera-${key}-profile-${card.dataset.serial}`;
        caption.htmlFor = field.id;
        row.append(caption, field);
        panel.append(row);

        const toggles = streams.map((stream) => card.querySelector(`[name="${stream}"]`));
        const update = () => {
            const active = streams.filter((stream, index) => toggles[index].checked);
            const modeLists = active.map((stream) => profiles[stream] ?? []);
            const modes = (modeLists[0] ?? []).filter((mode) => modeLists.every((list) => list.includes(mode)));
            const value = field.value || initial;
            const choices = modes.map((mode) => new Option(profileLabel(mode), mode));
            if (!modes.includes(value)) {
                const label = !modes.length ? "No profile available"
                    : value === "0x0x0" ? profileLabel(value) : profileLabel(value) + " (unavailable)";
                const current = new Option(label, value);
                if (!modes.length || value !== "0x0x0") current.dataset.unavailable = "true";
                choices.unshift(current);
            }
            field.replaceChildren(...choices);
            field.value = value;
            row.hidden = !active.length;
            field.disabled = !cameraEnabled.checked || !modes.length;
        };
        update();
        for (const toggle of [cameraEnabled, ...toggles]) toggle.addEventListener("change", update);
    }
    return panel;
}

byId("configure-realsense").addEventListener("click", () => {
    const report = hostReports.get(byId("recent-host").value);
    const saved = new Map((report.realsense_settings ?? []).map((camera) => [camera.serial, camera]));
    const detected = new Map((report.inventory.realsense?.devices ?? []).map((camera) => [camera.serial, camera]));
    const cards = [];
    for (const serial of new Set([...detected.keys(), ...saved.keys()])) {
        const options = saved.get(serial);
        const device = detected.get(serial);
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
            element("legend", device?.name ?? "RealSense · not detected"),
            element("span", [serial, device?.usb ? "USB " + device.usb : ""].filter(Boolean).join(" · "), "muted"),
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
            if (group === "streams") card.append(cameraVideoProfiles(card, device, options?.profiles));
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
    const profileFields = byId("camera-settings").querySelectorAll('select[data-profile]');
    for (const field of profileFields) {
        if (field.parentElement.hidden || !field.closest("fieldset").querySelector('[name="enabled"]').checked) continue;
        if (field.selectedOptions[0]?.dataset.unavailable) {
            const title = field.labels[0].textContent;
            const serial = field.closest("fieldset").dataset.serial;
            showCameraStatus(`${serial} · ${title}: choose an available profile or disable the affected stream.`, true);
            return;
        }
    }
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
        camera.profiles = Object.fromEntries(
            Array.from(card.querySelectorAll('select[data-profile]'))
                .filter((field) => !field.disabled && !field.parentElement.hidden && field.value !== field.dataset.initial)
                .map((field) => [field.dataset.profile, field.value])
        );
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
        report.realsense_settings = result.cameras;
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
