# \# SOS Resource Manager

#

# \## 1. Présentation du projet

#

# SOS Resource Manager est une plateforme d'aide à la décision destinée à optimiser la gestion des ressources de SOS Villages d'Enfants Tunisie.

#

# Elle vise à optimiser les achats, les stocks, l'affectation des ressources, la distribution et la planification logistique.

#

# L'organisation logistique retenue repose sur un entrepôt central et plusieurs établissements.

#

# \## 2. Technologies utilisées

#

# \- \*\*Python\*\* : développement des modèles.

# \- \*\*Gurobi (`gurobipy`)\*\* : résolution des problèmes d'optimisation.

# \- \*\*Pandas\*\* : manipulation des données.

# \- \*\*Streamlit\*\* : interface utilisateur.

# \- \*\*Plotly\*\* : visualisation des résultats.

# \- \*\*Folium\*\* : visualisation géographique si nécessaire.

# \- \*\*CSV / JSON\*\* : échange des données et gestion des scénarios.

#

# \## 3. Organisation des modules

#

# | Module | Responsabilité                                |

# | ------ | --------------------------------------------- |

# | M1     | Optimisation du réseau logistique             |

# | M2     | Estimation des besoins                        |

# | M3     | Optimisation des menus                        |

# | M4     | Optimisation des achats                       |

# | M5     | Gestion et optimisation des stocks            |

# | M6     | Allocation des ressources                     |

# | M7     | Optimisation des tournées de distribution     |

# | M8     | Planification du personnel et investissements |

#

# Chaque module possède son propre modèle d'optimisation.

#

# \## 4. Organisation des échanges

#

# Les modules échangent leurs résultats sous forme de fichiers CSV.

#

# Flux principal :

#

# M3 → M2 → M4 → M5 → M6 → M7 → M8

#

# M1 fournit également des informations sur le réseau logistique aux modules M5, M6 et M7.

#

# Les coûts de transport calculés par M7 peuvent alimenter M1.

#

# \## 5. Conventions communes

#

# \- Encodage des fichiers CSV : UTF-8.

# \- Noms de colonnes : `snake\_case`, sans accents.

# \- Identifiants : texte, par exemple `V01`, `S01`, `P01`.

# \- Coûts : DT.

# \- Distances : km.

# \- Quantités : kg.

# \- Périodes : entiers de 1 à 12.

# \- Chaque module lit les données nécessaires et produit ses propres résultats.

# \- Les données de référence communes ne doivent pas être modifiées directement par les modules.

#

# \## 6. Structure du dépôt

#

# \- `config/` : configuration commune, si nécessaire.

# \- `core/` : fonctions communes à plusieurs modules.

# \- `data/master/` : données de référence partagées.

# \- `data/module\_X/` : données propres à chaque module.

# \- `modules/` : modèles d'optimisation M1 à M8.

# \- `ui/` : interface utilisateur.

# \- `scenarios/` : scénarios de simulation.

# \- `outputs/` : résultats générés.

# \- `tests/` : tests des modules.

#

# \## 7. Contrat commun des modules

#

# L'interface commune attend notamment une fonction :

#

# `run(entrees: dict, params: dict) -> dict`

#

# Elle retourne :

#

# \- `status` : état de l'exécution.

# \- `resultats` : résultats sous forme de DataFrames.

# \- `kpi` : indicateurs de performance.

# \- `graphiques` : données nécessaires aux visualisations.

# \- `meta` : métadonnées, notamment le temps de résolution et la valeur de l'objectif.
