import { useEffect, useRef } from 'react';
import { useMarketStore } from '../store';
import type { MarketDataPayload } from '../lib/types';

export function useMarketSocket(url: string) {
    const { setMarketData, setConnectionStatus } = useMarketStore();
    const wsRef = useRef<WebSocket | null>(null);
    const reconnectTimeout = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

    useEffect(() => {
        let isMounted = true;
        
        const connect = () => {
            if (wsRef.current?.readyState === WebSocket.OPEN) return;
            
            console.log(`[WS] Connecting to ${url}...`);
            const ws = new WebSocket(url);
            wsRef.current = ws;

            ws.onopen = () => {
                if (isMounted) {
                    console.log(`[WS] Connected`);
                    setConnectionStatus(true);
                }
            };

            ws.onmessage = (event) => {
                if (!isMounted) return;
                try {
                    const data: MarketDataPayload = JSON.parse(event.data);
                    if (data.status !== 'waiting_for_data') {
                        setMarketData(data);
                    }
                } catch (err) {
                    console.error('[WS] Error parsing message:', err);
                }
            };

            ws.onclose = () => {
                if (isMounted) {
                    console.log(`[WS] Disconnected, reconnecting in 2s...`);
                    setConnectionStatus(false);
                    reconnectTimeout.current = setTimeout(connect, 2000);
                }
            };

            ws.onerror = (err) => {
                console.error('[WS] Error:', err);
                ws.close();
            };
        };

        connect();

        return () => {
            isMounted = false;
            clearTimeout(reconnectTimeout.current);
            if (wsRef.current) {
                wsRef.current.onclose = null; // Ngăn chặn trigger onclose gây loop
                wsRef.current.onerror = null;
                wsRef.current.onmessage = null;
                wsRef.current.onopen = null;
                wsRef.current.close();
            }
        };
    }, [url, setMarketData, setConnectionStatus]);
}
