import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { api } from '/tmp/frontend/src/apiClient.js';
import { ConsumerProfilesContent } from '/tmp/frontend/src/features/powerWall/ConsumerProfiles.jsx';
import '/tmp/frontend/src/styles.css';

function Lab() {
  const [data, setData] = useState(null); const [error,setError] = useState('');
  const load = () => api('/api/power-wall/consumer-profiles', {cache:'no-store'})
    .then(value => {setData(value);setError('');}).catch(() => setError('API'));
  useEffect(() => {load();},[]);
  return <main style={{maxWidth:1000,margin:'auto',padding:12,background:'var(--surface)',color:'var(--text)'}}>
    <h1>Fogyasztókorlátok – izolált labor</h1>
    <p>Szintetikus eszközök és állapotok, rögzített idő: 2026-12-02 10:00 UTC. Fizikai vezérlés nincs.</p>
    <ConsumerProfilesContent data={data} error={error} now={performance.now()} refresh={load} />
  </main>;
}
createRoot(document.getElementById('root')).render(<Lab />);
