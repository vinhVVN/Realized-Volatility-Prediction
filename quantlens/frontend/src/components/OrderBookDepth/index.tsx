import { useEffect, useRef } from 'react';
import { createChart, ColorType, AreaSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi } from 'lightweight-charts';
import { useMarketStore } from '../../store';

export const OrderBookDepth = () => {
    const chartContainerRef = useRef<HTMLDivElement>(null);
    const chartInstanceRef = useRef<IChartApi | null>(null);
    const bidSeriesRef = useRef<ISeriesApi<"Area"> | null>(null);
    const askSeriesRef = useRef<ISeriesApi<"Area"> | null>(null);

    useEffect(() => {
        if (!chartContainerRef.current) return;

        // Create chart
        const chart = createChart(chartContainerRef.current, {
            layout: {
                background: { type: ColorType.Solid, color: '#1e293b' },
                textColor: '#94a3b8',
            },
            grid: {
                vertLines: { color: 'rgba(255, 255, 255, 0.05)' },
                horzLines: { color: 'rgba(255, 255, 255, 0.05)' },
            },
            crosshair: {
                mode: 1, // Normal crosshair
            },
            rightPriceScale: {
                borderColor: 'rgba(255, 255, 255, 0.1)',
            },
            timeScale: {
                borderColor: 'rgba(255, 255, 255, 0.1)',
                timeVisible: true,
                secondsVisible: false,
                tickMarkFormatter: (time: number) => Number(time).toFixed(2),
            },
            localization: {
                timeFormatter: (time: number) => Number(time).toFixed(2),
            },
        });

        // Add Bid Series (Green)
        const bidSeries = chart.addSeries(AreaSeries, {
            lineColor: '#10b981',
            topColor: 'rgba(16, 185, 129, 0.4)',
            bottomColor: 'rgba(16, 185, 129, 0.0)',
            lineWidth: 2,
            priceFormat: { type: 'volume' } // Custom format for volume
        });

        // Add Ask Series (Red)
        const askSeries = chart.addSeries(AreaSeries, {
            lineColor: '#ef4444',
            topColor: 'rgba(239, 68, 68, 0.4)',
            bottomColor: 'rgba(239, 68, 68, 0.0)',
            lineWidth: 2,
            priceFormat: { type: 'volume' }
        });

        chartInstanceRef.current = chart;
        bidSeriesRef.current = bidSeries;
        askSeriesRef.current = askSeries;

        // Resize handler
        const handleResize = () => {
            if (chartContainerRef.current) {
                chart.applyOptions({
                    width: chartContainerRef.current.clientWidth,
                    height: chartContainerRef.current.clientHeight,
                });
            }
        };
        window.addEventListener('resize', handleResize);
        handleResize(); // Initial sizing

        // Note: Lightweight Charts expects X-axis to be time usually, 
        // but for an order book, X-axis is PRICE and Y-axis is VOLUME.
        // We will simulate it by plotting price on the X-axis (using a dummy time mapping)
        // However, a better approach for order book is a Bar or Line chart using price on X.
        // For simplicity and since lightweight-charts requires time-based X axis, 
        // we map price to timestamp format internally or use a generic area chart.
        // To do an order depth chart correctly with lightweight-charts:
        // We map Price -> time (in unix seconds format), Cumulative Volume -> value.
        // E.g. time = Math.floor(price)

        return () => {
            window.removeEventListener('resize', handleResize);
            chart.remove();
        };
    }, []);

    // Subscribe to Zustand store changes directly to avoid React re-renders!
    useEffect(() => {
        const unsubscribe = useMarketStore.subscribe((state) => {
            if (!state.book || !bidSeriesRef.current || !askSeriesRef.current || !chartInstanceRef.current) return;
            
            const book = state.book;
            
            // Reconstruct cumulative order book depth
            // We map price to 'time' axis (must be increasing). 
            // Lightweight charts needs unique strictly increasing timestamps.
            
            try {
                // Bids are sorted descending by default in backend. We need to reverse them for the chart (ascending price).
                const reversedBids = [...book.bids].reverse();
                
                let cumBidVol = 0;
                const bidData = reversedBids.map(b => {
                    cumBidVol += b[1];
                    return { 
                        time: b[0] as any, // using price as time (X-axis)
                        value: cumBidVol 
                    };
                });

                let cumAskVol = 0;
                const askData = book.asks.map(a => {
                    cumAskVol += a[1];
                    return { 
                        time: a[0] as any, 
                        value: cumAskVol 
                    };
                });

                // Set data
                if (bidData.length > 0) bidSeriesRef.current.setData(bidData);
                if (askData.length > 0) askSeriesRef.current.setData(askData);

                // Auto fit scale initially
                // chartInstanceRef.current.timeScale().fitContent();
            } catch (err) {
                // Ignore duplicate time errors when price levels clash
            }
        });

        return () => unsubscribe();
    }, []);

    return (
        <div className="panel">
            <div className="flex justify-between items-center mb-4">
                <h2 className="panel-title mb-0">Live Order Book Depth</h2>
            </div>
            <div ref={chartContainerRef} className="chart-container" style={{ height: '400px' }} />
            <p className="text-xs text-muted mt-4" style={{ color: 'var(--text-muted)' }}>
                X-Axis: Price (USDT) | Y-Axis: Cumulative Volume (BTC)
            </p>
        </div>
    );
};
