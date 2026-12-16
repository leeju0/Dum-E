// One frame is 20 ms. Keep a short lead-in so soft initial consonants survive.
export class Utterance {
  frames: Int16Array[] = [];
  quiet = 0;
  voiced = 0;
  noise = 0.001;
  private softFrames = 0;
  lastPreview = 0;
  private cached?: { voiced: number; result: Promise<string> };

  // The encoder trims the tail to 120 ms. More silence cannot change this audio.
  transcription(run: (pcm: string) => Promise<string>) {
    const voiced = this.voiced;
    if (this.cached?.voiced === voiced) return () => this.cached!.result;
    const pcm = this.encode();
    const stable = this.quiet >= 6;
    return () => {
      if (this.cached?.voiced === voiced) return this.cached.result;
      const result = pcm ? run(pcm) : Promise.resolve("");
      if (stable) this.cached = { voiced, result };
      return result;
    };
  }

  push(frame: Int16Array) {
    this.frames.push(frame);
    let power = 0;
    let correlation = 0;
    for (let i = 0; i < frame.length; i++) {
      power += frame[i] * frame[i];
      if (i) correlation += frame[i] * frame[i - 1];
    }
    const rms = Math.sqrt(power / frame.length) / 32768;
    // Require sustained energy for quiet syllables so a short tap cannot
    // keep resetting the silence clock. Do not learn speech as room noise.
    // Quiet voiced sounds have correlated neighboring samples, unlike hiss.
    const soft = rms > Math.max(0.0025, this.noise * 1.7) && correlation > power * 0.3;
    this.softFrames = soft ? this.softFrames + 1 : 0;
    if (rms > Math.max(0.008, this.noise * 3) || this.softFrames >= 2) {
      this.voiced++;
      this.quiet = 0;
    } else {
      if (!soft) this.noise = this.noise * 0.95 + rms * 0.05;
      this.quiet++;
    }
    if (this.quiet >= 100) return "stop";
    if (!this.voiced && this.frames.length > 15) this.frames.shift();
    if (this.frames.length >= 1300 || (this.frames.length >= 900 && this.quiet >= 15)) return "split";
    if (this.voiced >= 3 && (this.quiet === 6 ||
        (this.quiet === 0 && this.frames.length - this.lastPreview >= 40))) {
      this.lastPreview = this.frames.length;
      return "preview";
    }
  }

  encode() {
    if (this.voiced < 3) return "";
    const end = this.frames.length - Math.max(0, this.quiet - 6);
    return btoa(this.frames.slice(0, end).map(frame =>
      String.fromCharCode(...new Uint8Array(frame.buffer, frame.byteOffset, frame.byteLength))
    ).join(""));
  }
}

export function appendSpeech(base: string, speech: string) {
  return base + (base && speech && !/\s$/.test(base) ? " " : "") + speech;
}
