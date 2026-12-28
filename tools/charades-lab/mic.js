// The output remains silent. The owning page releases this port with each take.
class MonoInput extends AudioWorkletProcessor {
  process(inputs) {
    const samples = inputs[0]?.[0];
    if (samples) this.port.postMessage(samples);
    return true;
  }
}
registerProcessor("mono-input", MonoInput);
