"use client";

import { useEffect, useRef, useState } from "react";
import { streamUrl } from "@/lib/api";
import type { ProgressEvent } from "@/lib/types";

/** Subscribe to Server-Sent Events for live investigation progress. */
export function useInvestigationStream(id: string | null, enabled: boolean) {
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const sourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!id || !enabled) return;
    const source = new EventSource(streamUrl(id));
    sourceRef.current = source;
    source.onopen = () => setConnected(true);
    source.onmessage = (message) => {
      try {
        const event = JSON.parse(message.data) as ProgressEvent;
        if (event.event_type === "heartbeat") return;
        setEvents((previous) => [...previous, event].slice(-300));
      } catch {
        // Ignore malformed frames rather than breaking the dashboard.
      }
    };
    source.onerror = () => setConnected(false);
    return () => {
      source.close();
      sourceRef.current = null;
    };
  }, [id, enabled]);

  return { events, connected };
}
