import { useMarketStore } from '../../store';
import { motion } from 'framer-motion';

export const RiskGauge = () => {
    const ai = useMarketStore(state => state.ai);

    if (!ai) {
        return (
            <div className="panel mt-4">
                <h2 className="panel-title mb-4">Risk Regime Map</h2>
                <div className="text-gray-500 text-center py-4">Waiting for AI inference...</div>
            </div>
        );
    }

    const { risk_score, regime } = ai;

    const clamped_score = Math.min(100, Math.max(0, risk_score));

    // Define colors for the gauge
    const colors = {
        Stable: { text: 'text-emerald-400', hex: '#10b981' },
        Watch: { text: 'text-yellow-400', hex: '#facc15' },
        Risky: { text: 'text-orange-500', hex: '#f97316' },
        Critical: { text: 'text-red-500', hex: '#ef4444' }
    };

    const currentStyle = colors[regime as keyof typeof colors] || colors.Stable;

    return (
        <div className="panel mt-4">
            <h2 className="panel-title mb-4">Risk Regime Map</h2>
            
            <div className="flex flex-col items-center py-4">
                <div className={`text-3xl font-bold mb-2 ${currentStyle.text}`} style={{ color: currentStyle.hex }}>
                    {regime.toUpperCase()} VOLATILITY
                </div>
                <div className="text-sm" style={{ color: 'var(--text-muted)' }}>
                    Risk Score: {clamped_score.toFixed(1)} / 100
                </div>

                {/* Custom animated gauge bar */}
                <div className="w-full bg-gray-800 rounded-full h-4 mt-6 overflow-hidden" style={{ background: 'rgba(255,255,255,0.1)' }}>
                    <motion.div 
                        className="h-full rounded-full"
                        style={{ backgroundColor: currentStyle.hex }}
                        initial={{ width: 0 }}
                        animate={{ width: `${clamped_score}%`, backgroundColor: currentStyle.hex }}
                        transition={{ duration: 0.5, ease: "easeOut" }}
                    />
                </div>
                <div className="w-full flex justify-between text-xs mt-2" style={{ color: 'var(--text-muted)' }}>
                    <span>Stable (0)</span>
                    <span>Critical (100)</span>
                </div>
            </div>
        </div>
    );
};
