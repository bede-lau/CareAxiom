const SAMPLE_RATE = 16_000;
export const MAX_AUDIO_SECONDS = 60;
export const MAX_LOCAL_AUDIO_BYTES = 24 * 1024 * 1024;

function encodeWav(samples: Float32Array) {
  const wav = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(wav);
  const label = (offset: number, value: string) => {
    for (let index = 0; index < value.length; index += 1) {
      view.setUint8(offset + index, value.charCodeAt(index));
    }
  };

  label(0, "RIFF");
  view.setUint32(4, wav.byteLength - 8, true);
  label(8, "WAVE");
  label(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  label(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]));
    view.setInt16(44 + index * 2, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
  }
  return new Blob([wav], { type: "audio/wav" });
}

export async function prepareVoiceAudio(file: Blob) {
  if (!file.size || file.size > MAX_LOCAL_AUDIO_BYTES) {
    throw new Error("Choose a nonempty audio file smaller than 24 MB.");
  }
  if (!window.AudioContext || !window.OfflineAudioContext) {
    throw new Error("Audio processing is unavailable in this browser. You can type your question.");
  }
  const decoder = new AudioContext();
  let decoded: AudioBuffer;
  try {
    decoded = await decoder.decodeAudioData(await file.arrayBuffer());
  } catch {
    throw new Error("This audio format could not be read. Try a WAV or MP3 voice note.");
  } finally {
    await decoder.close();
  }
  if (decoded.duration < 0.25 || decoded.duration > MAX_AUDIO_SECONDS) {
    throw new Error("Choose a recording between one quarter second and one minute.");
  }
  const resampler = new OfflineAudioContext(1, Math.round(decoded.duration * SAMPLE_RATE), SAMPLE_RATE);
  const source = resampler.createBufferSource();
  source.buffer = decoded;
  source.connect(resampler.destination);
  source.start();
  const mono = await resampler.startRendering();
  return encodeWav(mono.getChannelData(0));
}
