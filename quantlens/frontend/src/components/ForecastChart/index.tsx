import { useEffect, useRef } from 'react';
import { createChart, ColorType, LineSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi } from 'lightweight-charts';
import { useMarketStore } from '../../store';

export const ForecastChart = () => {
    const chartContainerRef = useRef<HTMLDivElement>(null);
    const chartInstanceRef = useRef<IChartApi | null>(null);
    const rvSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
    const forecastSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
    const lastTimeRef = useRef<number>(0);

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
            timeScale: {
                timeVisible: true,
                secondsVisible: true,
                borderColor: 'rgba(255, 255, 255, 0.1)',
            },
            rightPriceScale: {
                borderColor: 'rgba(255, 255, 255, 0.1)',
            },
        });

        // Add Realized Volatility Series (Blue)
        const rvSeries = chart.addSeries(LineSeries, {
            color: '#3b82f6',
            lineWidth: 2,
            title: 'Realized Vol (10m)',
        });

        // Add Forecast RV Series (Purple)
        const forecastSeries = chart.addSeries(LineSeries, {
            color: '#a78bfa',
            lineWidth: 2,
            lineStyle: 1, // Dotted
            title: 'AI Forecast RV',
        });

        chartInstanceRef.current = chart;
        rvSeriesRef.current = rvSeries;
        forecastSeriesRef.current = forecastSeries;

        const handleResize = () => {
            if (chartContainerRef.current) {
                chart.applyOptions({
                    width: chartContainerRef.current.clientWidth,
                    height: chartContainerRef.current.clientHeight,
                });
            }
        };
        window.addEventListener('resize', handleResize);
        handleResize();

        return () => {
            window.removeEventListener('resize', handleResize);
            chart.remove();
        };
    }, []);

    // Subscribe to Zustand
    useEffect(() => {
        const unsubscribe = useMarketStore.subscribe((state) => {
            if (!state.features || !rvSeriesRef.current || !forecastSeriesRef.current) return;
            
            const { timestamp_ms, realized_volatility } = state.features;
            const forecast_rv = state.ai?.forecast_rv;
            
            // lightweight-charts needs time in seconds
            const timeInSeconds = Math.floor(timestamp_ms / 1000) as any;
            
            // Update only if we have a new time step to avoid duplicate time error
            if (timeInSeconds > lastTimeRef.current) {
                rvSeriesRef.current.update({ time: timeInSeconds, value: realized_volatility });
                
                if (forecast_rv !== undefined) {
                    forecastSeriesRef.current.update({ time: timeInSeconds, value: forecast_rv });
                }
                
                lastTimeRef.current = timeInSeconds;
            }
        });

        return () => unsubscribe();
    }, []);

    return (
        <div className="panel mt-4">
            <h2 className="panel-title mb-4">AI Volatility Forecast</h2>
            <div ref={chartContainerRef} className="chart-container" style={{ height: '300px' }} />
        </div>
    );
};
