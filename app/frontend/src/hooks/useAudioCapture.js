import { useCallback, useEffect, useRef, useState } from "react";

export function useAudioCapture({ onStarted, onStopped } = {}) {
  const [sessionStart, setSessionStart] = useState(null);
  const wsRef = useRef(null);
  const audioRef = useRef({
    audioContext: null,
    source: null,
    processor: null,
    stream: null
  });

  const startAudio = useCallback(async () => {
    const audioContext = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const source = audioContext.createMediaStreamSource(stream);
    const wsProtocol = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${wsProtocol}://${window.location.host}/v1/gemini/audio`);
    const processor = audioContext.createScriptProcessor(4096, 1, 1);

    processor.onaudioprocess = (event) => {
      const inputData = event.inputBuffer.getChannelData(0);
      const pcmData = new Int16Array(inputData.length);
      for (let i = 0; i < inputData.length; i += 1) {
        pcmData[i] = Math.max(-1, Math.min(1, inputData[i])) * 0x7fff;
      }
      if (ws.readyState === WebSocket.OPEN) ws.send(pcmData.buffer);
    };

    source.connect(processor);
    processor.connect(audioContext.destination);

    wsRef.current = ws;
    audioRef.current = { audioContext, source, processor, stream };
    const startTs = Date.now();
    setSessionStart(startTs);
    if (onStarted) onStarted(startTs);
  }, [onStarted]);

  const stopAudio = useCallback(async () => {
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }

    const { audioContext, source, processor, stream } = audioRef.current;
    if (source && processor) {
      try {
        source.disconnect(processor);
      } catch {
        // no-op
      }
    }
    if (processor) {
      try {
        processor.disconnect();
      } catch {
        // no-op
      }
    }
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
    if (audioContext) {
      await audioContext.close();
    }

    audioRef.current = {
      audioContext: null,
      source: null,
      processor: null,
      stream: null
    };

    setSessionStart(null);
    if (onStopped) onStopped();
  }, [onStopped]);

  useEffect(() => () => {
    if (wsRef.current) wsRef.current.close();
    const { stream, audioContext } = audioRef.current;
    if (stream) stream.getTracks().forEach((track) => track.stop());
    if (audioContext) audioContext.close();
  }, []);

  return {
    sessionStart,
    isRunning: !!sessionStart,
    startAudio,
    stopAudio
  };
}
