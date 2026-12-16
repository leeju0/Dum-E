import { useEffect, useRef } from "react";
import { bandCount, readBands } from "./voiceFeedback";

export function VoiceMeter({ analyser }: { analyser: AnalyserNode }) {
  const meter = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const bars = meter.current!.children;
    const bins = new Uint8Array(analyser.frequencyBinCount);
    const levels = new Float32Array(bandCount);
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    function draw() {
      analyser.getByteFrequencyData(bins);
      readBands(bins, analyser.context.sampleRate / analyser.fftSize, levels);
      levels.forEach((level, i) => {
        const bar = bars[i] as HTMLElement;
        bar.style.transform = "scaleY(" + (0.14 + (reduced.matches ? 0.25 : level * 0.86)) + ")";
        bar.style.opacity = String(0.35 + 0.65 * level);
      });
    }
    draw();
    const timer = window.setInterval(draw, 40);
    return () => window.clearInterval(timer);
  }, [analyser]);

  return <span className="voice-meter" ref={meter} aria-hidden="true">
    {Array.from({ length: bandCount }, (_, i) => <i key={i} />)}
  </span>;
}
