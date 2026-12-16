// Use the audio clock so transcription and UI work cannot delay a tap.
export function tapLoop(rate: number) {
  const samples = new Float32Array(Math.round(rate * 0.45));
  for (let i = 0; i < rate * 0.045; i++) {
    const t = i / rate;
    const phase = 2 * Math.PI * t;
    const attack = Math.min(1, t / 0.0015);
    samples[i] = 0.024 * attack * Math.exp(-160 * t) *
      (Math.sin(phase * 840) + 0.38 * Math.sin(phase * 1640));
  }
  return samples;
}

export function startTaps(context: AudioContext) {
  const samples = tapLoop(context.sampleRate);
  const buffer = context.createBuffer(1, samples.length, context.sampleRate);
  buffer.copyToChannel(samples, 0);
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  // Keep the feedback out of the microphone analysis and transcription graph.
  source.connect(context.destination);
  source.start(context.currentTime + 0.08);
  return () => {
    source.stop();
    source.disconnect();
  };
}

export const bandCount = 24;

export function readBands(bins: Uint8Array, hzPerBin: number, levels: Float32Array) {
  let start = Math.max(1, Math.round(80 / hzPerBin));
  for (let i = 0; i < levels.length; i++) {
    const end = Math.max(start + 1, Math.round(80 * 80 ** ((i + 1) / levels.length) / hzPerBin));
    let peak = 0;
    for (let j = start; j < Math.min(end, bins.length); j++) peak = Math.max(peak, bins[j]);
    levels[i] = Math.max(peak / 255, levels[i] * 0.78);
    start = end;
  }
}
