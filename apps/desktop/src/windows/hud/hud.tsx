import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

function HudOrb() {
  return <div aria-label="Aura HUD Orb">Aura Orb</div>;
}

createRoot(document.getElementById('hud-root')!).render(
  <StrictMode>
    <HudOrb />
  </StrictMode>,
);
