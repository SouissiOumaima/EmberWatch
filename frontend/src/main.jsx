import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { MotionConfig } from 'framer-motion';
import '@fontsource-variable/inter';
import 'leaflet/dist/leaflet.css';
import './styles.css';
import App from './App.jsx';
import { PrefsProvider, SessionProvider } from './state/session.jsx';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <PrefsProvider>
          <SessionProvider>
            <App />
          </SessionProvider>
        </PrefsProvider>
      </BrowserRouter>
    </MotionConfig>
  </React.StrictMode>,
);
