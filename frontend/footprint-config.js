/* Traductions et équivalence affichées dans l'estimation d'usage. */
window.LabibFootprintConfig = {
  language: "fr",
  // Philips CorePro LEDbulb ND 8-60W A60 E27 830, puissance nominale de 8 W.
  // https://www.assets.lighting.philips.com/is/content/PhilipsLighting/fp929001162232-pss-global
  ledWatts: 8,
  translations: {
    fr: {
      locale: "fr-FR",
      close: "Fermer",
      more: "En savoir plus",
      title: "Votre consommation estimée",
      energyRange: "Fourchette d’énergie",
      carbon: "Émissions",
      family: "Famille",
      unclassified: "Non classé",
      estimated: "Estimation pour cette requête à partir de données de référence.",
      simulated: "Estimation en mode simulation pour cette requête.",
      catalogue: "Estimation à partir des valeurs de référence du modèle.",
      retry: "Cette estimation rassemble les deux réponses demandées pour votre requête.",
      message: (energy, water) => `Vous avez consommé ≈ ${energy} Wh d’énergie et ${water} mL d’eau.`,
      led: (minutes, watts) => `Environ ${minutes} min d’éclairage avec une ampoule LED de ${watts} W.`,
      session: (energy, water) => `Session · ≈ ${energy} Wh · ${water} mL d’eau`,
      range: (low, high) => `${low} à ${high} Wh`,
      noRange: "Fourchette indisponible",
      suggestion: (model, saving) => `Essayer ${model} pourrait économiser environ ${saving} % d’énergie selon les comparaisons de référence.`,
      bounds: "La longueur de votre texte se situe hors des longueurs observées. L’estimation utilise la limite la plus proche.",
      how: "Comment ça marche",
      explanations: [
        "Nous estimons l’énergie à partir de la longueur du texte et des caractéristiques du modèle.",
        "Chaque point représente un modèle. La couleur indique sa famille et la hauteur résume ses résultats aux tests de capacités.",
        "En allant vers la droite, chaque graduation correspond à dix fois plus d’énergie."
      ],
      chartEnergy: "Énergie de référence (Wh)",
      chartAbility: "Indice de capacités",
      chartLabel: "Énergie et indice de capacités des modèles, par famille",
      chartHighlight: (model) => `Votre modèle en évidence · ${model}`,
      chartMissing: "Ce modèle ne figure pas sur le graphique car son indice de capacités est indisponible.",
      chartUnavailable: "La comparaison des familles est indisponible.",
      chartLoading: "Chargement de la comparaison…"
    }
  }
};
