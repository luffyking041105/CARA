// These four screens exist in the Stitch export only as generic placeholder cards (no dedicated design was exported),
// and the functionality does not exist yet. `planned` describes what is intended, NOT what is available.
// (Recommendations and the Conversation Assistant are now implemented: pages/RecommendationsPage.jsx and
// pages/AssistantPage.jsx, backed by the CARA API.)
export const placeholderPages = [
  {
    path: 'insights',
    title: 'Journey Insights & Analytics',
    icon: 'insights',
    planned:
      'Planned: journey-level summaries of vehicle, driver and environment states. No journey data is recorded or stored in this prototype.',
  },
  {
    path: 'settings',
    title: 'System & Simulator Settings',
    icon: 'settings',
    planned: 'Planned: simulator and display settings. There are no settings to change yet.',
  },
];
