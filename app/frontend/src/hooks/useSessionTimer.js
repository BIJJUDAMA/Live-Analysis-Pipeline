import { useEffect, useState } from "react";

export function useSessionTimer(sessionStart) {
  const [elapsed, setElapsed] = useState("00:00:00");

  useEffect(() => {
    if (!sessionStart) {
      setElapsed("00:00:00");
      return undefined;
    }

    const timer = setInterval(() => {
      const diff = Math.floor((Date.now() - sessionStart) / 1000);
      const hrs = String(Math.floor(diff / 3600)).padStart(2, "0");
      const mins = String(Math.floor((diff % 3600) / 60)).padStart(2, "0");
      const secs = String(diff % 60).padStart(2, "0");
      setElapsed(`${hrs}:${mins}:${secs}`);
    }, 1000);

    return () => clearInterval(timer);
  }, [sessionStart]);

  return elapsed;
}
