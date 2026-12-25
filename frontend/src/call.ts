/** A voice call with Gemini: microphone in, voice out. The page opens it with a pass that works once. */

export type Who = "me" | "ai";
export type CallState = "connecting" | "listening" | "speaking";
type Tool = { id: string; name: string; args?: Record<string, unknown> };
export type Handlers = {
  onState: (state: CallState) => void;
  /** Words arrive in pieces. `fresh` starts a new line. */
  onWords: (who: Who, text: string, fresh: boolean) => void;
  onTool: (name: string, args: Record<string, string>) => Promise<unknown>;
  onEnd: (problem: string) => void;
};
export type LiveCall = { end: () => void; tell: (text: string) => void };
type Pass = { token: string; model: string; seconds: number };

const HOST =
  "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContentConstrained";

const toBase64 = (piece: Int16Array) => btoa(String.fromCharCode(...new Uint8Array(piece.buffer)));

function toSound(data: string): Float32Array<ArrayBuffer> {
  const bytes = Uint8Array.from(atob(data), (char) => char.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  return Float32Array.from({ length: bytes.length >> 1 }, (_, i) => view.getInt16(i * 2, true) / 32768);
}

/** Call this directly from a click: browsers only allow sound and the microphone then. */
export async function startCall(getPass: () => Promise<Pass>, on: Handlers): Promise<LiveCall> {
  const sound = new AudioContext();
  let mic: MediaStream | undefined;
  let socket: WebSocket | undefined;
  let clock = 0;
  let over = false;
  const playing = new Set<AudioBufferSourceNode>();
  let free = 0; // When the voice queued so far has finished.

  function end(problem = "") {
    if (over) return;
    over = true;
    clearTimeout(clock);
    mic?.getTracks().forEach((track) => track.stop());
    socket?.close();
    void sound.close();
    on.onEnd(problem);
  }
  const send = (message: object) => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  };
  const hush = () => {
    playing.forEach((source) => source.stop());
    playing.clear();
    free = 0;
  };
  function play(data: string) {
    const samples = toSound(data);
    if (!samples.length) return;
    const buffer = sound.createBuffer(1, samples.length, 24000);
    buffer.copyToChannel(samples, 0);
    const source = sound.createBufferSource();
    source.buffer = buffer;
    source.connect(sound.destination);
    free = Math.max(free, sound.currentTime + 0.06);
    source.start(free);
    free += buffer.duration;
    playing.add(source);
    on.onState("speaking");
    source.onended = () => {
      playing.delete(source);
      if (!playing.size && !over) on.onState("listening");
    };
  }

  try {
    on.onState("connecting");
    void sound.resume();
    if (!navigator.mediaDevices) throw new Error("This browser cannot use a microphone here.");
    mic = await navigator.mediaDevices
      .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .catch(() => {
        throw new Error("The call needs your microphone. Allow it in the browser and try again.");
      });
    await sound.audioWorklet.addModule(new URL("./mic.worklet.js", import.meta.url).href);
    const pass = await getPass();
    const line = new WebSocket(`${HOST}?access_token=${pass.token}`);
    socket = line;
    line.binaryType = "arraybuffer";

    let last: Who | null = null;
    const words = (who: Who, text?: string) => {
      if (!text) return;
      on.onWords(who, text, last !== who);
      last = who;
    };
    async function runTools(calls: Tool[]) {
      const answers = [];
      for (const { id, name, args } of calls) {
        const given = Object.fromEntries(
          Object.entries(args ?? {}).map(([key, value]) => [key, String(value)]),
        );
        const response = await on.onTool(name, given).catch(() => ({ error: "This did not work. Say so." }));
        answers.push({ id, name, response });
      }
      send({ toolResponse: { functionResponses: answers } });
    }
    line.onopen = () => send({ setup: { model: `models/${pass.model}` } });
    line.onclose = () => end(last ? "" : "The voice service did not answer. Please try again later.");
    line.onmessage = ({ data }) => {
      const answer = JSON.parse(typeof data === "string" ? data : new TextDecoder().decode(data));
      if (answer.setupComplete) {
        const source = sound.createMediaStreamSource(mic!);
        const node = new AudioWorkletNode(sound, "mic", { numberOfOutputs: 0, channelCount: 1 });
        node.port.onmessage = (event: MessageEvent<Int16Array>) =>
          send({
            realtimeInput: { audio: { data: toBase64(event.data), mimeType: "audio/pcm;rate=16000" } },
          });
        source.connect(node);
        send({ realtimeInput: { text: "(The caller is on the line. Greet them.)" } });
        on.onState("listening");
      }
      const content = answer.serverContent;
      if (content?.interrupted) hush();
      words("me", content?.inputTranscription?.text);
      words("ai", content?.outputTranscription?.text);
      for (const part of content?.modelTurn?.parts ?? []) if (part.inlineData) play(part.inlineData.data);
      if (answer.toolCall) void runTools(answer.toolCall.functionCalls ?? []);
    };
    clock = window.setTimeout(
      () => end("Demo calls last up to four minutes. You can call again."),
      pass.seconds * 1000,
    );
  } catch (error) {
    end(error instanceof Error ? error.message : "The call could not start.");
  }
  return { end: () => end(), tell: (text) => send({ realtimeInput: { text } }) };
}
