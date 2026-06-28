import { memo } from 'react';
import { useMarketStore } from '../../store';
import { motion, AnimatePresence } from 'framer-motion';

// Component to animate number changes
const AnimatedValue = ({ value, prefix = '', suffix = '', decimals = 2 }: { value: number, prefix?: string, suffix?: string, decimals?: number }) => {
    return (
        <AnimatePresence mode="popLayout">
            <motion.span
                key={value}
                initial={{ y: -10, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                exit={{ y: 10, opacity: 0 }}
                transition={{ duration: 0.2 }}
                style={{ display: 'inline-block' }}
            >
                {prefix}{(value || 0).toFixed(decimals)}{suffix}
            </motion.span>
        </AnimatePresence>
    );
};

export const FeatureInspector = memo(() => {
    const features = useMarketStore(state => state.features);

    if (!features) {
        return (
            <div className="panel">
                <h2 className="panel-title">Microstructure Features</h2>
                <div style={{ color: 'var(--text-muted)' }}>Waiting for data...</div>
            </div>
        );
    }

    const { wap, spread_rel, volume_imbalance, realized_volatility } = features;

    // Imbalance color: + is green (buy pressure), - is red (sell pressure)
    const imbalanceClass = volume_imbalance > 0 ? 'up' : volume_imbalance < 0 ? 'down' : '';

    return (
        <div className="panel">
            <h2 className="panel-title">Microstructure Features</h2>
            <div className="feature-grid">
                
                <div className="feature-card">
                    <div className="feature-label">Weighted Average Price (WAP)</div>
                    <div className="feature-value">
                        <AnimatedValue value={wap} prefix="$" decimals={2} />
                    </div>
                </div>

                <div className="feature-card">
                    <div className="feature-label">Bid/Ask Spread</div>
                    <div className="feature-value" style={{ color: 'var(--accent-blue)' }}>
                        <AnimatedValue value={spread_rel * 100} suffix="%" decimals={4} />
                    </div>
                </div>

                <div className="feature-card">
                    <div className="feature-label">Volume Imbalance</div>
                    <div className={`feature-value ${imbalanceClass}`}>
                        <AnimatedValue value={volume_imbalance} prefix={volume_imbalance > 0 ? '+' : ''} decimals={4} />
                    </div>
                </div>

                <div className="feature-card">
                    <div className="feature-label">Realized Volatility (10m)</div>
                    <div className="feature-value" style={{ color: '#a78bfa' }}>
                        <AnimatedValue value={realized_volatility} decimals={6} />
                    </div>
                </div>

            </div>
        </div>
    );
});
