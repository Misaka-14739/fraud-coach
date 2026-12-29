// Only a deliberate stop uploads speech. Keep unfinished drafts in the current page.
let voiceCancel = null;
window.addEventListener("pagehide", () => voiceCancel?.());
document.addEventListener("visibilitychange", () => {
  if (document.hidden && $("voiceStop") && !$("voiceStop").hidden) voiceCancel?.();
});

function attachVoice() {
  const input = $("input");
  input.insertAdjacentHTML("beforebegin", `
    <div class="voiceBar">
      <button type="button" id="voiceStart">
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
          <rect x="9" y="2" width="6" height="13" rx="3"/>
          <path d="M5 11a7 7 0 0 0 14 0M12 18v4M9 22h6"/>
        </svg>语音输入
      </button>
      <span id="voiceHint" role="status">停止后送 OpenAI 转写，可能计费</span>
      <meter id="voiceMeter" aria-label="麦克风音量" hidden></meter>
      <button type="button" id="voiceCancelBtn" hidden>取消</button>
      <button type="button" id="voiceStop" hidden>停止并转写</button>
    </div>`);
  const start = $("voiceStart"), stop = $("voiceStop"), cancel = $("voiceCancelBtn");
  const hint = $("voiceHint"), meter = $("voiceMeter");
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode || !window.AudioContext) {
    start.hidden = true;
    hint.textContent = "语音输入请用新版 Chrome 或 Edge 打开本机地址。";
    return;
  }
  start.onclick = async () => {
    if (busy || input.disabled || voiceCancel) return;
    busy = true;
    controls(true);
    start.hidden = true;
    cancel.hidden = false;
    hint.textContent = "正在打开麦克风…";
    meter.value = 0;
    stop.textContent = "停止并转写";
    const abort = new AbortController(), blocks = [];
    let stream, context, node, timer, deadline, samples = 0, stopping = false;
    function release() {
      clearInterval(timer);
      clearTimeout(deadline);
      stream?.getTracks().forEach(track => track.stop());
      node?.disconnect();
      if (context && context.state !== "closed") context.close().catch(() => {});
      context = null;
    }
    function finish(message) {
      if (abort.signal.aborted) return;
      abort.abort();
      release();
      blocks.length = 0;
      cancel.onclick = stop.onclick = null;
      voiceCancel = null;
      busy = false;
      if (!input.isConnected) return;
      start.hidden = false;
      stop.hidden = meter.hidden = cancel.hidden = true;
      hint.textContent = message;
      controls(false);
      input.focus();
    }
    voiceCancel = cancel.onclick = () => finish("已取消，可重新录音或打字");
    async function upload() {
      release();
      stop.hidden = meter.hidden = true;
      hint.textContent = "正在转写…";
      cancel.textContent = "放弃结果";
      deadline = setTimeout(() => finish("转写超时，请重试或打字"), 55000);
      try {
        const response = await fetch("/sessions/" + session.id + "/voice?version=" + session.version, {
          method: "POST", body: new Blob(blocks, { type: "audio/pcm" }), signal: abort.signal
        });
        const result = await response.json();
        if (abort.signal.aborted || !input.isConnected) return;
        if (!response.ok) return finish(result.error || "转写失败，请重试");
        input.value += result.text;
        input.dispatchEvent(new Event("input"));
        input.scrollTop = input.scrollHeight;
        finish(input.value.length > input.maxLength
          ? "已超过 600 字，请删减后发送" : "已转写，请核对金额和姓名后发送");
      } catch {
        finish("转写失败，请检查网络或改用文字");
      }
    }
    cancel.textContent = "取消";
    // Always ask for the microphone on a user action, never when entering a session.
    try {
      context = new AudioContext({ sampleRate: 16000 });
      await context.resume();
      if (abort.signal.aborted) return;
      await context.audioWorklet.addModule("/static/voice-pcm.js?v=17a");
      if (abort.signal.aborted) return;
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (abort.signal.aborted) return release();
      if (document.hidden) return finish("页面已切换，录音已取消");
      const track = stream.getAudioTracks()[0];
      track.onended = () => finish("麦克风已断开，请重新录音");
      node = new AudioWorkletNode(context, "voice-pcm", { channelCount: 1, channelCountMode: "explicit" });
      const began = performance.now();
      // Keep the recording in memory at the limit. Never auto-upload or discard it.
      function atLimit() {
        if (stopping) return;
        stopping = true;
        node.port.onmessage = null;
        release();
        meter.hidden = true;
        hint.textContent = "已录满 2 分钟，等待确认";
        stop.textContent = "转写录音";
        stop.onclick = upload;
      }
      function tick() {
        const elapsed = Math.floor((performance.now() - began) / 1000);
        hint.textContent = "录音中 " + Math.floor(elapsed / 60) + ":" + String(elapsed % 60).padStart(2, "0") + " / 2:00";
        if (elapsed >= 120) atLimit();
      }
      stop.onclick = () => {
        if (stopping) return;
        stopping = true;
        stop.hidden = true;
        clearInterval(timer);
        node.port.postMessage("flush");
        track.stop();
        deadline = setTimeout(() => finish("录音中断，请重试"), 2500);
      };
      node.port.onmessage = ({ data }) => {
        if (abort.signal.aborted) return;
        if (data === null) return upload();
        samples += data.length;
        const limit = 16000 * 120;
        blocks.push(samples > limit ? data.subarray(0, data.length - (samples - limit)) : data);
        if (samples >= limit && !stopping) return atLimit();
        let peak = 0;
        for (const n of data) peak = Math.max(peak, Math.abs(n));
        meter.value = Math.max(meter.value * 0.85, Math.min(1, peak / 12000));
      };
      node.onprocessorerror = () => finish("无法处理录音，请重新录音");
      context.createMediaStreamSource(stream).connect(node).connect(context.destination);
      stop.hidden = meter.hidden = false;
      tick();
      timer = setInterval(tick, 250);
    } catch (error) {
      finish(error.name === "NotAllowedError" ? "请允许浏览器使用麦克风，或直接打字" : "麦克风不可用，请检查设备或改用文字");
    }
  };
}
