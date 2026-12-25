// Turns the microphone's sound into 16,000 samples a second, 16-bit, in pieces of a tenth of a second.
class Mic extends AudioWorkletProcessor {
  piece = new Int16Array(1600);
  filled = 0;
  sum = 0;
  count = 0;
  place = 0;

  process([input]) {
    for (const sample of input[0] ?? []) {
      this.sum += sample;
      this.count++;
      this.place += 16000 / sampleRate;
      if (this.place < 1) continue;
      this.place -= 1;
      const level = Math.max(-1, Math.min(1, this.sum / this.count));
      this.sum = this.count = 0;
      this.piece[this.filled++] = level * 32767;
      if (this.filled === this.piece.length) {
        this.port.postMessage(this.piece.slice());
        this.filled = 0;
      }
    }
    return true;
  }
}
registerProcessor("mic", Mic);
