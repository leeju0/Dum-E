// Downmix and average input samples into 20 ms mono frames at 16 kHz.
class Microphone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.phase = this.sum = this.count = this.index = 0;
    this.frame = new Int16Array(320);
  }
  process([channels]) {
    if (!channels.length) return true;
    for (let i = 0; i < channels[0].length; i++) {
      for (const channel of channels) this.sum += channel[i];
      this.count += channels.length;
      this.phase += 16000;
      if (this.phase < sampleRate) continue;
      this.phase -= sampleRate;
      this.frame[this.index++] = Math.round(32767 * Math.max(-1, Math.min(1, this.sum / this.count)));
      this.sum = this.count = 0;
      if (this.index === 320) {
        this.port.postMessage(this.frame);
        this.index = 0;
      }
    }
    return true;
  }
}
registerProcessor("microphone", Microphone);
