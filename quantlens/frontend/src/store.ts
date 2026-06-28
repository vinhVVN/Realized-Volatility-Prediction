import { create } from 'zustand';
import type { MarketDataPayload, FeatureSnapshot, BookSnapshot } from './lib/types';

interface MarketState {
    features: FeatureSnapshot | null;
    book: BookSnapshot | null;
    isConnected: boolean;
    lastUpdateMs: number;
    setMarketData: (data: MarketDataPayload) => void;
    setConnectionStatus: (status: boolean) => void;
}

export const useMarketStore = create<MarketState>((set) => ({
    features: null,
    book: null,
    isConnected: false,
    lastUpdateMs: 0,
    setMarketData: (data) => set((state) => ({
        features: data.features || state.features,
        book: data.book || state.book,
        lastUpdateMs: Date.now(),
    })),
    setConnectionStatus: (status) => set({ isConnected: status }),
}));
