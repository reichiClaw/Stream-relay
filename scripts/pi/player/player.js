(function () {
  const video = document.getElementById("video");
  const frame = document.getElementById("webrtc-frame");
  const overlay = document.getElementById("overlay");
  const status = document.getElementById("status");
  const details = document.getElementById("details");

  let failures = 0;
  let activeHls = null;

  function setStatus(message, extra) {
    status.textContent = message;
    details.textContent = extra || "";
    overlay.classList.remove("hidden");
  }

  function hideOverlaySoon() {
    window.setTimeout(() => overlay.classList.add("hidden"), 4000);
  }

  function showVideo() {
    frame.style.display = "none";
    video.style.display = "block";
  }

  function showFrame() {
    video.style.display = "none";
    frame.style.display = "block";
  }

  async function loadConfig() {
    const response = await fetch("/config.json", { cache: "no-store" });
    if (!response.ok) {
      throw new Error("Could not load /config.json");
    }
    return response.json();
  }

  async function checkUrl(url) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 3500);
    try {
      const response = await fetch(url, { cache: "no-store", signal: controller.signal });
      return response.ok;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function retry(config, reason) {
    failures += 1;
    const retrySeconds = config.retrySeconds || 5;
    setStatus("Stream unavailable; retrying", reason + " (failure " + failures + ")");
    if (failures >= (config.reloadAfterFailures || 30)) {
      window.location.reload();
      return;
    }
    window.setTimeout(() => start(config), retrySeconds * 1000);
  }

  function playHls(config) {
    showVideo();
    setStatus("Connecting with HLS", config.hlsUrl);

    if (activeHls) {
      activeHls.destroy();
      activeHls = null;
    }

    const canNativeHls = video.canPlayType("application/vnd.apple.mpegurl");
    if (window.Hls && window.Hls.isSupported()) {
      activeHls = new window.Hls({
        lowLatencyMode: true,
        backBufferLength: 30
      });
      activeHls.loadSource(config.hlsUrl);
      activeHls.attachMedia(video);
      activeHls.on(window.Hls.Events.MANIFEST_PARSED, function () {
        video.play().then(hideOverlaySoon).catch(function (error) {
          retry(config, "Autoplay failed: " + error.message);
        });
      });
      activeHls.on(window.Hls.Events.ERROR, function (_, data) {
        if (data && data.fatal) {
          retry(config, "HLS error: " + data.type);
        }
      });
    } else if (canNativeHls) {
      video.src = config.hlsUrl;
      video.play().then(hideOverlaySoon).catch(function (error) {
        retry(config, "Autoplay failed: " + error.message);
      });
    } else {
      retry(config, "No HLS player is available. Check hls.min.js.");
    }
  }

  async function playWebrtc(config) {
    showFrame();
    setStatus("Connecting with WebRTC", config.webrtcPageUrl);
    const healthy = await checkUrl(config.webrtcPageUrl).catch(() => false);
    if (!healthy) {
      playHls(config);
      return;
    }
    frame.src = config.webrtcPageUrl;
    hideOverlaySoon();
  }

  async function start(existingConfig) {
    const config = existingConfig || await loadConfig();
    if (config.preferredMode === "webrtc") {
      playWebrtc(config);
    } else {
      const healthy = await checkUrl(config.hlsUrl).catch(() => false);
      if (healthy) {
        playHls(config);
      } else if (config.webrtcPageUrl) {
        playWebrtc(config);
      } else {
        retry(config, "HLS endpoint is not reachable.");
      }
    }
  }

  window.addEventListener("error", function (event) {
    setStatus("Player error", event.message || "Unknown browser error");
  });

  start().catch(function (error) {
    setStatus("Startup failed", error.message);
    window.setTimeout(() => window.location.reload(), 10000);
  });
})();
