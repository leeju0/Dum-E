import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { startTaps } from "./voiceFeedback.ts";
import { appendSpeech, Utterance } from "./dictation.ts";

type Phase = "idle" | "starting" | "listening" | "finishing";

export function useDictation(setInput: (value: string) => void, setError: (value: string) => void,
  onSilence: (text: string) => void) {
  const submitFinal = useRef(onSilence);
  useLayoutEffect(() => { submitFinal.current = onSilence; });
  const [phase, setPhase] = useState<Phase>("idle");
  const [analyser, setAnalyser] = useState<AnalyserNode | null>(null);
  const session = useRef<{ cancel: () => void; finish: () => void } | null>(null);
  useEffect(() => {
    const close = () => session.current?.cancel();
    window.addEventListener("pagehide", close);
    return () => {
      window.removeEventListener("pagehide", close);
      close();
    };
  }, []);

  async function start(original: string) {
    if (session.current) return;
    setError("");
    setPhase("starting");
    let stream: MediaStream | undefined;
    let context: AudioContext | undefined;
    let meter: AnalyserNode | undefined;
    let stopTaps: (() => void) | undefined;
    let node: AudioWorkletNode | undefined;
    let chunk = new Utterance();
    let base = original;
    let ending = false;
    let autoSend = false;
    let running = false;
    let timeout: number;
    const jobs: { transcribe: () => Promise<string>; commit: boolean }[] = [];
    const current = { cancel, finish };
    session.current = current;
    const active = () => session.current === current;

    function release() {
      stopTaps?.();
      stopTaps = undefined;
      if (meter) {
        meter.disconnect();
        meter = undefined;
        setAnalyser(null);
      }
      clearTimeout(timeout);
      if (node) {
        node.port.onmessage = null;
        node.disconnect();
      }
      stream?.getTracks().forEach(track => track.stop());
      if (context && context.state !== "closed") void context.close();
      context = undefined;
    }
    function cancel() {
      if (!active()) return;
      session.current = null;
      release();
      setPhase("idle");
    }
    function fail(message: string) {
      if (!active()) return;
      cancel();
      setError(message);
    }
    async function drain() {
      if (running) return;
      running = true;
      try {
        while (active() && jobs.length) {
          const { transcribe, commit } = jobs.shift()!;
          const text = await transcribe();
          if (!active()) return;
          const draft = appendSpeech(base, text);
          setInput(draft);
          if (commit) base = draft;
        }
        if (active() && ending) {
          cancel();
          if (base === original) setError("목소리가 잘 들리지 않았어요. 다시 말씀해 주세요.");
          else if (autoSend) submitFinal.current(base);
        }
      } catch {
        fail("음성을 인식하지 못했어요. 설정에서 음성 인식 모델을 확인해 주세요.");
      } finally {
        running = false;
      }
    }
    function enqueue(commit: boolean) {
      // Keep finalized segments, but coalesce previews while Whisper is busy.
      if (jobs.at(-1)?.commit === false) jobs.pop();
      jobs.push({ transcribe: chunk.transcription(pcm => invoke<string>("transcribe", { pcm })), commit });
      if (commit) {
        const next = new Utterance();
        next.quiet = chunk.quiet;
        next.noise = chunk.noise;
        chunk = next;
      }
      void drain();
    }
    function finish() {
      if (!active() || ending) return;
      ending = true;
      release();
      setPhase("finishing");
      enqueue(true);
    }
    try {
      if (!navigator.mediaDevices?.getUserMedia) return fail("이 창에서 마이크를 사용할 수 없어요.");
      context = new AudioContext();
      const ready = context.resume().catch(() => false);
      stream = await navigator.mediaDevices.getUserMedia({ audio: {
        channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true,
      } });
      if (!active() || !context) return release();
      stream.getAudioTracks()[0].onended = finish;
      timeout = window.setTimeout(() => fail("마이크를 준비하지 못했어요. 다시 시도해 주세요."), 5000);
      const [resumed] = await Promise.all([ready, context.audioWorklet.addModule("/microphone.js")]);
      clearTimeout(timeout);
      if (resumed === false) return fail("오디오를 시작하지 못했어요. 다시 시도해 주세요.");
      if (!active() || ending) return;
      node = new AudioWorkletNode(context, "microphone");
      const stalled = () => fail("마이크에서 소리가 들어오지 않아요. 입력 장치를 확인해 주세요.");
      node.onprocessorerror = stalled;
      timeout = window.setTimeout(stalled, 3000);
      node.port.onmessage = ({ data }: MessageEvent<Int16Array>) => {
        if (!active() || ending) return;
        clearTimeout(timeout);
        timeout = window.setTimeout(stalled, 3000);
        const action = chunk.push(data);
        if (action === "stop") {
          autoSend = true;
          finish();
        }
        else if (action) enqueue(action === "split");
      };
      meter = context.createAnalyser();
      meter.fftSize = 2048;
      meter.minDecibels = -76;
      meter.maxDecibels = -24;
      meter.smoothingTimeConstant = 0.45;
      setAnalyser(meter);
      context.createMediaStreamSource(stream).connect(meter).connect(node).connect(context.destination);
      stopTaps = startTaps(context);
      setPhase("listening");
    } catch (error) {
      fail(error instanceof DOMException && error.name === "NotAllowedError"
        ? "시스템 설정의 개인정보 보호 및 보안에서 마이크 접근을 허용해 주세요."
        : "마이크를 시작하지 못했어요. 입력 장치와 권한을 확인해 주세요.");
    }
  }
  return { phase, analyser, start, cancel: () => session.current?.cancel(), finish: () => session.current?.finish() };
}
