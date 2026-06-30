import { useMarketStore } from '../../store';
import { motion } from 'framer-motion';

export const VolatilityGauge = () => {
    const features = useMarketStore(state => state.features);

    if (!features || features.forecast_rv === undefined) {
        return null;
    }

    const { forecast_rv } = features;
    
    // Determine Regime based on Optiver typical ranges 
    // (e.g. 0.001 is low, 0.003 is mid, >0.005 is high)
    let regime = "LOW";
    let colorClass = "text-emerald-400";
    let barColor = "#10b981"; // Emerald
    let percentage = 20;

    if (forecast_rv > 0.005) {
        regime = "HIGH";
        colorClass = "text-red-500";
        barColor = "#ef4444"; // Red
        percentage = 90;
    } else if (forecast_rv > 0.002) {
        regime = "MEDIUM";
        colorClass = "text-yellow-400";
        barColor = "#facc15"; // Yellow
        percentage = 60;
    }

    return (
        <div className="panel mt-4">
            <h2 className="panel-title mb-4">Risk Regime Map</h2>
            
            <div className="flex flex-col items-center py-4">
                <div className={`text-3xl font-bold mb-2 ${colorClass}`} style={{ color: barColor }}>
                    {regime} VOLATILITY
                </div>
                <div className="text-sm" style={{ color: 'var(--text-muted)' }}>
                    AI Predicted RV: {forecast_rv.toFixed(6)}
                </div>

                {/* Custom animated gauge bar */}
                <div className="w-full bg-gray-800 rounded-full h-4 mt-6 overflow-hidden" style={{ background: 'rgba(255,255,255,0.1)' }}>
                    <motion.div 
                        className="h-full rounded-full"
                        style={{ backgroundColor: barColor }}
                        initial={{ width: 0 }}
                        animate={{ width: `${percentage}%`, backgroundColor: barColor }}
                        transition={{ duration: 0.5, ease: "easeOut" }}
                    />
                </div>
                <div className="w-full flex justify-between text-xs mt-2" style={{ color: 'var(--text-muted)' }}>
                    <span>Low (0.00)</span>
                    <span>High (0.005+)</span>
                </div>
            </div>
        </div>
    );
};
