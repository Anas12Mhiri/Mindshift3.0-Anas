/* Données extraites du dataset MindShift 3.0 nettoyé (médianes des mesures uniques).
   Généré automatiquement — ne pas modifier à la main. */
window.ECO_DATA = {
 "tiers": {
  "light": {
   "n": 17,
   "E": 0.547,
   "C": 0.181,
   "W": 2.3,
   "TTFT": 0.43,
   "Code": 23.0,
   "Sci": 41.0,
   "IF": 33.5
  },
  "medium": {
   "n": 21,
   "E": 3.497,
   "C": 1.235,
   "W": 14.71,
   "TTFT": 0.57,
   "Code": 33.0,
   "Sci": 53.0,
   "IF": 39.0
  },
  "reasoning": {
   "n": 19,
   "E": 3.859,
   "C": 1.206,
   "W": 18.37,
   "TTFT": 17.1,
   "Code": 76.0,
   "Sci": 79.0,
   "IF": 66.0
  },
  "powerful": {
   "n": 13,
   "E": 12.468,
   "C": 4.24,
   "W": 57.32,
   "TTFT": 39.56,
   "Code": 79.0,
   "Sci": 83.0,
   "IF": 57.0
  },
  "mediumCombined": {
   "n": 40,
   "E": 3.699,
   "C": 1.221,
   "W": 17.29
  }
 },
 "models": [
  {
   "name": "Llama 3.2 3B",
   "company": "Meta",
   "host": "AWS",
   "tier": "light",
   "reasoning": false,
   "local": true,
   "ttft": 0.43,
   "tps": 51.0,
   "code": 8.0,
   "sci": 26.0,
   "ifb": 26.0,
   "aaii": null,
   "days": 224,
   "byLength": {
    "300": {
     "E": 0.1806,
     "C": 0.0542,
     "W": 0.953,
     "est": false
    },
    "1000": {
     "E": 0.5466,
     "C": 0.1797,
     "W": 2.885,
     "est": false
    },
    "1500": {
     "E": 0.8165,
     "C": 0.2646,
     "W": 4.309,
     "est": false
    },
    "2000": {
     "E": 1.5508,
     "C": 0.4652,
     "W": 8.185,
     "est": false
    }
   }
  },
  {
   "name": "Llama 3.1 8B",
   "company": "Meta",
   "host": "AWS",
   "tier": "light",
   "reasoning": false,
   "local": true,
   "ttft": 0.28,
   "tps": 200.0,
   "code": 12.0,
   "sci": 26.0,
   "ifb": 29.0,
   "aaii": 12.0,
   "days": 227,
   "byLength": {
    "300": {
     "E": 0.0488,
     "C": 0.016,
     "W": 0.255,
     "est": false
    },
    "1000": {
     "E": 0.1659,
     "C": 0.0507,
     "W": 0.707,
     "est": false
    },
    "1500": {
     "E": 0.3983,
     "C": 0.1214,
     "W": 1.521,
     "est": false
    },
    "2000": {
     "E": 0.5849,
     "C": 0.1755,
     "W": 3.087,
     "est": false
    }
   }
  },
  {
   "name": "GPT-4.1 nano",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "light",
   "reasoning": false,
   "local": false,
   "ttft": 0.43,
   "tps": 127.0,
   "code": 33.0,
   "sci": 51.0,
   "ifb": 32.0,
   "aaii": 13.0,
   "days": 228,
   "byLength": {
    "300": {
     "E": 0.1933,
     "C": 0.0661,
     "W": 0.807,
     "est": false
    },
    "1000": {
     "E": 0.5304,
     "C": 0.181,
     "W": 2.298,
     "est": false
    },
    "1500": {
     "E": 0.8252,
     "C": 0.281,
     "W": 3.524,
     "est": false
    },
    "2000": {
     "E": 0.8028,
     "C": 0.2729,
     "W": 3.707,
     "est": false
    }
   }
  },
  {
   "name": "Mistral NeMo",
   "company": "Mistral AI",
   "host": "Azure",
   "tier": "light",
   "reasoning": false,
   "local": false,
   "ttft": 0.37,
   "tps": 99.0,
   "code": 6.0,
   "sci": 31.0,
   "ifb": null,
   "aaii": null,
   "days": 70,
   "byLength": {
    "300": {
     "E": 0.1912,
     "C": 0.0662,
     "W": 0.666,
     "est": false
    },
    "1000": {
     "E": 0.6278,
     "C": 0.2174,
     "W": 2.164,
     "est": false
    },
    "1500": {
     "E": 0.9831,
     "C": 0.3423,
     "W": 3.371,
     "est": false
    },
    "2000": {
     "E": 1.6711,
     "C": 0.5785,
     "W": 5.758,
     "est": true
    }
   }
  },
  {
   "name": "GPT-4o mini",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "medium",
   "reasoning": false,
   "local": false,
   "ttft": 0.53,
   "tps": 54.0,
   "code": 23.0,
   "sci": 43.0,
   "ifb": 31.0,
   "aaii": null,
   "days": 227,
   "byLength": {
    "300": {
     "E": 0.6551,
     "C": 0.226,
     "W": 2.931,
     "est": false
    },
    "1000": {
     "E": 1.9344,
     "C": 0.6597,
     "W": 8.65,
     "est": false
    },
    "1500": {
     "E": 3.7636,
     "C": 1.3135,
     "W": 16.909,
     "est": false
    },
    "2000": {
     "E": 6.071,
     "C": 2.0642,
     "W": 28.035,
     "est": false
    }
   }
  },
  {
   "name": "GPT-4.1 mini",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "medium",
   "reasoning": false,
   "local": false,
   "ttft": 0.5,
   "tps": 72.0,
   "code": 48.0,
   "sci": 66.0,
   "ifb": 38.0,
   "aaii": 23.0,
   "days": 228,
   "byLength": {
    "300": {
     "E": 0.5437,
     "C": 0.1878,
     "W": 2.406,
     "est": false
    },
    "1000": {
     "E": 1.6406,
     "C": 0.5599,
     "W": 7.237,
     "est": false
    },
    "1500": {
     "E": 2.5618,
     "C": 0.8867,
     "W": 10.89,
     "est": false
    },
    "2000": {
     "E": 3.3767,
     "C": 1.1481,
     "W": 15.593,
     "est": false
    }
   }
  },
  {
   "name": "Claude 3.5 Haiku",
   "company": "Anthropic",
   "host": "Anthropic",
   "tier": "medium",
   "reasoning": false,
   "local": false,
   "ttft": 0.69,
   "tps": 48.0,
   "code": 31.0,
   "sci": 41.0,
   "ifb": 43.0,
   "aaii": 19.0,
   "days": 143,
   "byLength": {
    "300": {
     "E": 0.9927,
     "C": 0.3041,
     "W": 5.214,
     "est": false
    },
    "1000": {
     "E": 4.4355,
     "C": 1.3547,
     "W": 23.41,
     "est": false
    },
    "1500": {
     "E": 8.0499,
     "C": 2.5201,
     "W": 42.357,
     "est": false
    },
    "2000": {
     "E": 11.8058,
     "C": 3.6057,
     "W": 62.31,
     "est": true
    }
   }
  },
  {
   "name": "GPT-5 mini (minimal)",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "medium",
   "reasoning": false,
   "local": false,
   "ttft": 0.86,
   "tps": 74.0,
   "code": 55.0,
   "sci": 69.0,
   "ifb": 46.0,
   "aaii": 21.0,
   "days": 223,
   "byLength": {
    "300": {
     "E": 0.5694,
     "C": 0.1955,
     "W": 2.548,
     "est": false
    },
    "1000": {
     "E": 1.6525,
     "C": 0.5669,
     "W": 7.361,
     "est": false
    },
    "1500": {
     "E": 2.4618,
     "C": 0.8409,
     "W": 10.68,
     "est": false
    },
    "2000": {
     "E": 2.5822,
     "C": 0.878,
     "W": 11.924,
     "est": false
    }
   }
  },
  {
   "name": "o4-mini (high)",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "reasoning",
   "reasoning": true,
   "local": false,
   "ttft": 47.68,
   "tps": 122.5,
   "code": 86.0,
   "sci": 78.0,
   "ifb": 69.0,
   "aaii": 33.0,
   "days": 216,
   "byLength": {
    "300": {
     "E": 3.1927,
     "C": 1.0855,
     "W": 14.666,
     "est": false
    },
    "1000": {
     "E": 6.5542,
     "C": 2.2654,
     "W": 26.145,
     "est": false
    },
    "1500": {
     "E": 6.8901,
     "C": 2.3864,
     "W": 28.315,
     "est": false
    },
    "2000": {
     "E": 3.431,
     "C": 1.1665,
     "W": 15.844,
     "est": false
    }
   }
  },
  {
   "name": "Gemini 2.5 Pro Vertex",
   "company": "Google",
   "host": "Google",
   "tier": "reasoning",
   "reasoning": true,
   "local": false,
   "ttft": 33.83,
   "tps": 134.0,
   "code": 80.0,
   "sci": 84.0,
   "ifb": 49.0,
   "aaii": 35.0,
   "days": 219,
   "byLength": {
    "300": {
     "E": 2.0383,
     "C": 0.4708,
     "W": 2.803,
     "est": false
    },
    "1000": {
     "E": 2.8068,
     "C": 0.6484,
     "W": 3.86,
     "est": false
    },
    "1500": {
     "E": 3.1651,
     "C": 0.7311,
     "W": 4.353,
     "est": false
    },
    "2000": {
     "E": 4.6926,
     "C": 1.084,
     "W": 6.453,
     "est": false
    }
   }
  },
  {
   "name": "Claude 3.7 Sonnet",
   "company": "Anthropic",
   "host": "Anthropic",
   "tier": "reasoning",
   "reasoning": true,
   "local": false,
   "ttft": 16.05,
   "tps": 72.0,
   "code": 47.0,
   "sci": 77.0,
   "ifb": 48.0,
   "aaii": 50.0,
   "days": 72,
   "byLength": {
    "300": {
     "E": 0.9874,
     "C": 0.3671,
     "W": 4.169,
     "est": false
    },
    "1000": {
     "E": 3.0795,
     "C": 1.1163,
     "W": 10.981,
     "est": false
    },
    "1500": {
     "E": 5.4954,
     "C": 1.9298,
     "W": 18.159,
     "est": false
    },
    "2000": {
     "E": 8.1964,
     "C": 2.9711,
     "W": 29.229,
     "est": true
    }
   }
  },
  {
   "name": "GPT-5 (low)",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "reasoning",
   "reasoning": true,
   "local": false,
   "ttft": 17.1,
   "tps": 102.0,
   "code": 76.0,
   "sci": 81.0,
   "ifb": 67.0,
   "aaii": 39.0,
   "days": 222,
   "byLength": {
    "300": {
     "E": 2.9666,
     "C": 1.0087,
     "W": 13.563,
     "est": false
    },
    "1000": {
     "E": 6.3869,
     "C": 2.1812,
     "W": 29.344,
     "est": false
    },
    "1500": {
     "E": 8.6598,
     "C": 2.9443,
     "W": 38.871,
     "est": false
    },
    "2000": {
     "E": 11.5388,
     "C": 3.9232,
     "W": 53.285,
     "est": false
    }
   }
  },
  {
   "name": "Grok 3 mini Reasoning (high)",
   "company": "xAI",
   "host": "xAI",
   "tier": "reasoning",
   "reasoning": true,
   "local": false,
   "ttft": 11.83,
   "tps": 177.0,
   "code": 70.0,
   "sci": 79.0,
   "ifb": 46.0,
   "aaii": 32.0,
   "days": 227,
   "byLength": {
    "300": {
     "E": 0.3687,
     "C": 0.1419,
     "W": 1.247,
     "est": false
    },
    "1000": {
     "E": 0.9581,
     "C": 0.3689,
     "W": 3.24,
     "est": false
    },
    "1500": {
     "E": 1.5284,
     "C": 0.5884,
     "W": 5.169,
     "est": false
    },
    "2000": {
     "E": 3.1919,
     "C": 1.2289,
     "W": 10.795,
     "est": false
    }
   }
  },
  {
   "name": "GPT-5 mini (medium)",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "powerful",
   "reasoning": true,
   "local": false,
   "ttft": 29.49,
   "tps": 73.0,
   "code": 69.0,
   "sci": 80.0,
   "ifb": 71.0,
   "aaii": 39.0,
   "days": 223,
   "byLength": {
    "300": {
     "E": 2.2501,
     "C": 0.7663,
     "W": 10.15,
     "est": false
    },
    "1000": {
     "E": 5.0979,
     "C": 1.7416,
     "W": 19.959,
     "est": false
    },
    "1500": {
     "E": 4.8739,
     "C": 1.6596,
     "W": 20.566,
     "est": false
    },
    "2000": {
     "E": 4.6002,
     "C": 1.5641,
     "W": 21.243,
     "est": false
    }
   }
  },
  {
   "name": "Claude 4 Opus",
   "company": "Anthropic",
   "host": "Anthropic",
   "tier": "powerful",
   "reasoning": true,
   "local": false,
   "ttft": 39.56,
   "tps": 42.0,
   "code": 64.0,
   "sci": 80.0,
   "ifb": 54.0,
   "aaii": 54.0,
   "days": 228,
   "byLength": {
    "300": {
     "E": 1.3498,
     "C": 0.4125,
     "W": 7.029,
     "est": false
    },
    "1000": {
     "E": 5.3084,
     "C": 1.6754,
     "W": 28.017,
     "est": false
    },
    "1500": {
     "E": 10.6186,
     "C": 3.3087,
     "W": 55.234,
     "est": false
    },
    "2000": {
     "E": 16.1052,
     "C": 4.8315,
     "W": 85.001,
     "est": false
    }
   }
  },
  {
   "name": "DeepSeek V3.2",
   "company": "DeepSeek",
   "host": "DeepSeek",
   "tier": "powerful",
   "reasoning": true,
   "local": false,
   "ttft": 65.95,
   "tps": 31.0,
   "code": 86.0,
   "sci": 84.0,
   "ifb": 61.0,
   "aaii": 42.0,
   "days": 125,
   "byLength": {
    "300": {
     "E": 17.178,
     "C": 10.3068,
     "W": 119.574,
     "est": false
    },
    "1000": {
     "E": 22.6481,
     "C": 13.5888,
     "W": 157.65,
     "est": false
    },
    "1500": {
     "E": 24.3369,
     "C": 14.6021,
     "W": 169.406,
     "est": false
    },
    "2000": {
     "E": 28.6904,
     "C": 17.2142,
     "W": 199.71,
     "est": false
    }
   }
  },
  {
   "name": "GPT-5 (high)",
   "company": "OpenAI",
   "host": "Azure",
   "tier": "powerful",
   "reasoning": true,
   "local": false,
   "ttft": 88.64,
   "tps": 102.0,
   "code": 85.0,
   "sci": 85.0,
   "ifb": 73.0,
   "aaii": 45.0,
   "days": 214,
   "byLength": {
    "300": {
     "E": 13.0351,
     "C": 4.4319,
     "W": 60.194,
     "est": false
    },
    "1000": {
     "E": 21.3738,
     "C": 7.3009,
     "W": 97.599,
     "est": false
    },
    "1500": {
     "E": 25.8874,
     "C": 8.8017,
     "W": 112.861,
     "est": false
    },
    "2000": {
     "E": 15.7003,
     "C": 5.3381,
     "W": 72.502,
     "est": false
    }
   }
  }
 ],
 "source": {
  "name": "MindShift 3.0 \u2014 master_environmental_dataset.csv (cleaned)",
  "period": "Sep 2025 \u2013 May 2026 (unique, non-frozen measurements)",
  "basis": "Median per model; reply lengths of 300 / 1,000 / 1,500 / 2,000 generated tokens",
  "note": "Per-request impacts are modelled estimates from the dataset, not metered measurements."
 }
};
