import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { MotionConfig } from 'framer-motion';
import '@fontsource-variable/inter';
import 'leaflet/dist/leaflet.css';
import './styles.css';
import App from './App.jsx';
import { ToastProvider } from './components/Toasts.jsx';
import { PrefsProvider, SessionProvider } from './state/session.jsx';

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <MotionConfig reducedMotion="user">
      {/* the two behaviours of React Router 7, taken now: no warning in the console */}
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <PrefsProvider>
          <SessionProvider>
            <ToastProvider>
              <App />
            </ToastProvider>
          </SessionProvider>
        </PrefsProvider>
      </BrowserRouter>
    </MotionConfig>
  </React.StrictMode>,
);
