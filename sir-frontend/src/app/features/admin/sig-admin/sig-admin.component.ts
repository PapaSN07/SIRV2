import { AfterViewInit, Component, ElementRef, OnDestroy, OnInit, ViewChild, computed, inject, signal } from '@angular/core';
import { DatePipe, DecimalPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import * as L from 'leaflet';
import { SigAdminService } from '../services/sig-admin.service';
import {
  CarteReseauSig,
  Defauts100Km,
  FeederSig,
  NoeudSigAdmin,
  PosteCarteSig,
  SigListeParams,
  StationSig,
  SyntheseSig,
  TronconCarteSig,
  TronconSigAdmin,
} from '../../../shared/models/sig.models';
import { PageHeaderComponent } from '../../../shared/ui/page-header/page-header.component';
import { AdminNavComponent } from '../../../shared/ui/admin-nav/admin-nav.component';
import { PaginatorComponent } from '../../../shared/ui/paginator/paginator.component';

type OngletSig = 'synthese' | 'defauts' | 'stations' | 'feeders' | 'troncons' | 'noeuds' | 'carte';

const ONGLETS: { id: OngletSig; libelle: string; icone: string }[] = [
  { id: 'synthese', libelle: 'Synthèse', icone: 'dashboard' },
  { id: 'defauts', libelle: 'Défauts aux 100 km', icone: 'query_stats' },
  { id: 'stations', libelle: 'Postes sources SIG', icone: 'domain' },
  { id: 'feeders', libelle: 'Feeders SIG', icone: 'cable' },
  { id: 'troncons', libelle: 'Tronçons SIG', icone: 'timeline' },
  { id: 'noeuds', libelle: 'Nœuds', icone: 'hub' },
  { id: 'carte', libelle: 'Localisation', icone: 'map' },
];

// Couleurs de l'export ArcGIS « DAKAR HTA.mxd » (comme la carte autonome carte_dakar_hta.html)
const COULEUR_SOUTERRAIN = '#a900e6';
const COULEUR_AERIEN = '#ff0000';
const COULEUR_POSTE = '#38a800';
type ModeCouleur = 'depart' | 'type' | 'categorie';
/** Couleur stable d'un départ (même formule que la carte autonome). */
function teinteDepart(nom: string): string {
  let h = 0;
  for (const ch of nom) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return `hsl(${h}, 70%, 42%)`;
}
interface ElementCarte {
  genre: 'noeud' | 'troncon';
  id: number;
  depart: string;
  libelle: string;
  detail: string;
  recherche: string;
  couleurType: string;
  couleurCategorie: string;
  couche: L.CircleMarker | L.Polyline;
  resume: string;
  km: number;
}
const normaliser = (t: string) => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const COULEURS = ['#5b2a9e', '#e6007e', '#f58220', '#1e9e6a', '#2e3192', '#e5484d', '#fdb913', '#7a1fa2'];

/** Administration → SIG : consultation de la topologie importée du SIG (lecture seule). */
@Component({
  selector: 'sir-sig-admin',
  standalone: true,
  imports: [FormsModule, DatePipe, DecimalPipe, PageHeaderComponent, AdminNavComponent, PaginatorComponent],
  templateUrl: './sig-admin.component.html',
  styleUrl: './sig-admin.component.scss',
})
export class SigAdminComponent implements OnInit, AfterViewInit, OnDestroy {
  private readonly sig = inject(SigAdminService);

  readonly onglets = ONGLETS;
  readonly onglet = signal<OngletSig>('synthese');
  readonly pageSize = 20;
  readonly page = signal(1);
  readonly total = signal(0);
  readonly recherche = signal('');
  readonly tri = signal('');
  readonly loading = signal(false);
  readonly error = signal<string | null>(null);

  // Filtres
  readonly filtreFeeder = signal('');
  readonly filtreStation = signal('');
  readonly filtreCategorie = signal('');
  readonly filtreLocalisation = signal<'' | 'localise' | 'non_localise'>('');
  readonly filtreRattachement = signal<'' | 'rattache' | 'non_rattache'>('');

  readonly synthese = signal<SyntheseSig | null>(null);
  readonly stations = signal<StationSig[]>([]);
  readonly feeders = signal<FeederSig[]>([]);
  readonly troncons = signal<TronconSigAdmin[]>([]);
  readonly noeuds = signal<NoeudSigAdmin[]>([]);

  // Défauts aux 100 km
  readonly annees = [new Date().getFullYear(), new Date().getFullYear() - 1, new Date().getFullYear() - 2];
  readonly moisListe = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'];
  readonly defautsAnnee = signal(new Date().getFullYear());
  readonly defautsMois = signal<number | null>(null);
  readonly defauts = signal<Defauts100Km | null>(null);
  readonly defautsVue = signal<'service' | 'feeder' | 'nature'>('service');
  readonly defautsFiltre = signal('');
  readonly feedersDefautsFiltres = computed(() => {
    const t = this.defautsFiltre().trim().toLowerCase();
    const lignes = this.defauts()?.par_feeder ?? [];
    return t ? lignes.filter((l) => (l.libelle + ' ' + (l.detail ?? '')).toLowerCase().includes(t)) : lignes;
  });
  readonly maxNature = computed(() => Math.max(1, ...(this.defauts()?.par_nature ?? []).map((n) => n.defauts)));

  // Carte : postes et tracés des tronçons (départ, station ou tout l'export ArcGIS de Dakar)
  readonly carteCible = signal<{ nom_feeder?: string; station?: string; tout?: boolean } | null>(null);
  readonly carteReseau = signal<CarteReseauSig | null>(null);
  readonly carteLegende = signal<{ categorie: string; couleur: string; nombre: number; ligne?: boolean }[]>([]);
  readonly carteKm = computed(() =>
    Math.round((this.carteReseau()?.troncons ?? []).reduce((s, t) => s + (t.longueur_m ?? 0), 0) / 100) / 10,
  );
  readonly afficherPostes = signal(true);
  readonly afficherTroncons = signal(true);
  readonly modeCouleur = signal<ModeCouleur>('depart');
  readonly departChoisi = signal('');
  readonly carteDeparts = signal<string[]>([]);
  readonly carteRecherche = signal('');
  readonly carteResultats = signal<{ index: number; libelle: string; detail: string }[]>([]);
  readonly carteAffiche = signal<{ postes: number; troncons: number; km: number } | null>(null);
  private elements: ElementCarte[] = [];
  private index: string[] = [];
  readonly carteSaisie = signal('');
  @ViewChild('carte') private carteElement?: ElementRef<HTMLDivElement>;
  private carte: L.Map | null = null;
  private couche: L.LayerGroup | null = null;
  private coucheTroncons: L.LayerGroup | null = null;
  private rendu: L.Canvas | null = null;
  private observateur: ResizeObserver | null = null;
  private detruit = false;
  private delai: ReturnType<typeof setTimeout> | null = null;

  ngOnInit(): void {
    this.charger();
  }

  ngAfterViewInit(): void {
    // La carte est créée à l'ouverture de l'onglet Localisation (conteneur visible), pas ici :
    // créée masquée (taille nulle), Leaflet garde un cadrage faux.
    if (this.onglet() === 'carte') this.initCarte();
  }

  ngOnDestroy(): void {
    this.detruit = true;
    this.supprimerCarte();
  }

  changerOnglet(onglet: OngletSig): void {
    this.onglet.set(onglet);
    this.page.set(1);
    this.recherche.set('');
    this.tri.set('');
    this.error.set(null);
    if (onglet === 'carte') {
      setTimeout(() => this.initCarte());
      return;
    }
    this.charger();
  }

  onRecherche(texte: string): void {
    this.recherche.set(texte);
    if (this.delai) clearTimeout(this.delai);
    this.delai = setTimeout(() => {
      this.page.set(1);
      this.charger();
    }, 300);
  }

  appliquerFiltres(): void {
    this.page.set(1);
    this.charger();
  }

  reinitialiserFiltres(): void {
    this.filtreFeeder.set('');
    this.filtreStation.set('');
    this.filtreCategorie.set('');
    this.filtreLocalisation.set('');
    this.filtreRattachement.set('');
    this.appliquerFiltres();
  }

  onPage(page: number): void {
    this.page.set(page);
    this.charger();
  }

  trier(colonne: string): void {
    this.tri.set(this.tri() === colonne ? '-' + colonne : colonne);
    this.page.set(1);
    this.charger();
  }

  iconeTri(colonne: string): string {
    if (this.tri() === colonne) return 'arrow_upward';
    if (this.tri() === '-' + colonne) return 'arrow_downward';
    return 'unfold_more';
  }

  /** Depuis une ligne : voir les tronçons / nœuds d'un départ ou d'une station. */
  voirTroncons(nomFeeder: string): void {
    this.filtreFeeder.set(nomFeeder);
    this.changerOnglet('troncons');
  }

  voirNoeuds(filtre: { nom_feeder?: string; station?: string; categorie?: string }): void {
    this.filtreFeeder.set(filtre.nom_feeder ?? '');
    this.filtreStation.set(filtre.station ?? '');
    this.filtreCategorie.set(filtre.categorie ?? '');
    this.changerOnglet('noeuds');
  }

  voirCarte(cible: { nom_feeder?: string; station?: string }): void {
    this.carteSaisie.set(cible.nom_feeder ?? cible.station ?? '');
    this.changerOnglet('carte');
    this.chargerCarte(cible);
  }

  /** Tout le réseau de l'export ArcGIS (Dakar) : postes et tracés. */
  carteToutDakar(): void {
    this.chargerCarte({ tout: true });
  }

  basculerCouche(couche: 'postes' | 'troncons', visible: boolean): void {
    (couche === 'postes' ? this.afficherPostes : this.afficherTroncons).set(visible);
    const groupe = couche === 'postes' ? this.couche : this.coucheTroncons;
    if (!this.carte || !groupe) return;
    if (visible) groupe.addTo(this.carte);
    else this.carte.removeLayer(groupe);
  }

  rechercherCarte(type: 'feeder' | 'station'): void {
    const valeur = this.carteSaisie().trim();
    if (!valeur) return;
    this.chargerCarte(type === 'feeder' ? { nom_feeder: valeur } : { station: valeur });
  }

  changerPeriodeDefauts(annee: number, mois: number | null): void {
    this.defautsAnnee.set(annee);
    this.defautsMois.set(mois);
    this.charger();
  }

  pourcentage(n: number, total: number): number {
    return total > 0 ? Math.round((n / total) * 1000) / 10 : 0;
  }

  private params(): SigListeParams {
    return {
      page: this.page(),
      page_size: this.pageSize,
      q: this.recherche(),
      tri: this.tri() || undefined,
      nom_feeder: this.filtreFeeder() || undefined,
      station: this.filtreStation() || undefined,
      categorie: this.filtreCategorie() || undefined,
      localisation: this.filtreLocalisation() || undefined,
      rattachement: this.filtreRattachement() || undefined,
    };
  }

  private charger(): void {
    const onglet = this.onglet();
    if (onglet === 'carte') return;
    this.loading.set(true);
    this.error.set(null);
    const erreur = (err: Error) => {
      this.error.set(err.message);
      this.loading.set(false);
    };
    const fin = () => this.loading.set(false);
    const p = this.params();
    switch (onglet) {
      case 'defauts':
        this.sig
          .defauts100km({ annee: this.defautsAnnee(), mois: this.defautsMois() ?? undefined })
          .subscribe({ next: (d) => (this.defauts.set(d), fin()), error: erreur });
        break;
      case 'synthese':
        this.sig.synthese().subscribe({ next: (s) => (this.synthese.set(s), fin()), error: erreur });
        break;
      case 'stations':
        this.sig.stations(p).subscribe({ next: (r) => (this.stations.set(r.items), this.total.set(r.total), fin()), error: erreur });
        break;
      case 'feeders':
        this.sig.feeders(p).subscribe({ next: (r) => (this.feeders.set(r.items), this.total.set(r.total), fin()), error: erreur });
        break;
      case 'troncons':
        this.sig.troncons(p).subscribe({ next: (r) => (this.troncons.set(r.items), this.total.set(r.total), fin()), error: erreur });
        break;
      case 'noeuds':
        this.sig.noeuds(p).subscribe({ next: (r) => (this.noeuds.set(r.items), this.total.set(r.total), fin()), error: erreur });
        break;
    }
  }

  /** Carte utilisable : créée, non supprimée et attachée au conteneur affiché. */
  private carteVivante(): boolean {
    const carte = this.carte;
    return (
      carte !== null &&
      !!this.carteElement &&
      carte.getContainer() === this.carteElement.nativeElement &&
      this.carteElement.nativeElement.isConnected &&
      !!carte.getPane('mapPane')
    );
  }

  private supprimerCarte(): void {
    this.observateur?.disconnect();
    this.observateur = null;
    try {
      this.carte?.remove();
    } catch {
      // carte déjà supprimée
    }
    this.carte = null;
    this.couche = null;
    this.coucheTroncons = null;
    this.rendu = null;
    this.elements = [];
    this.index = [];
  }

  private initCarte(): void {
    if (this.detruit || !this.carteElement) return;
    if (this.carteVivante()) {
      this.carte?.invalidateSize();
      return;
    }
    // Carte d'un affichage précédent (retour sur la page, conteneur recréé) : on repart de zéro
    this.supprimerCarte();
    this.carte = L.map(this.carteElement.nativeElement, { minZoom: 6, maxZoom: 19 }).fitBounds([
      [12.2, -17.6],
      [16.75, -11.3],
    ]);
    const fonds = {
      'Plan (OpenStreetMap)': L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '© OpenStreetMap',
      }),
      'Satellite (Esri)': L.tileLayer(
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        { maxZoom: 19, attribution: '© Esri' },
      ),
    };
    fonds['Plan (OpenStreetMap)'].addTo(this.carte);
    L.control.layers(fonds, undefined, { position: 'topright' }).addTo(this.carte);
    this.carte.on('zoomend', () => {
      const rayon = this.rayonPoste();
      for (const e of this.elements) if (e.couche instanceof L.CircleMarker) e.couche.setRadius(rayon);
    });
    L.control.scale({ imperial: false }).addTo(this.carte);
    this.rendu = L.canvas({ padding: 0.5, tolerance: 6 });
    this.coucheTroncons = L.layerGroup().addTo(this.carte);
    this.couche = L.layerGroup().addTo(this.carte);
    const conteneur = this.carteElement.nativeElement;
    this.observateur = new ResizeObserver(() => {
      // Onglet masqué (taille nulle) ou carte supprimée : rien à recalculer
      if (conteneur.offsetWidth > 0 && this.carteVivante()) this.carte?.invalidateSize();
    });
    this.observateur.observe(conteneur);
    this.dessiner();
  }

  private chargerCarte(cible: { nom_feeder?: string; station?: string; tout?: boolean }): void {
    this.carteCible.set(cible);
    this.loading.set(true);
    this.error.set(null);
    const params = cible.tout ? {} : { nom_feeder: cible.nom_feeder, station: cible.station };
    this.sig.carteReseau(params).subscribe({
      next: (reseau) => {
        this.carteReseau.set(reseau);
        this.loading.set(false);
        this.dessiner();
      },
      error: (err: Error) => {
        this.error.set(err.message);
        this.loading.set(false);
      },
    });
  }

  private dessiner(): void {
    if (!this.carteVivante()) {
      // Carte absente ou supprimée : initCarte la recrée puis rappelle dessiner()
      // (seulement sur l'onglet affiché : un conteneur détaché ne donnerait jamais une carte valide)
      if (this.onglet() === 'carte' && this.carteElement?.nativeElement.isConnected) this.initCarte();
      return;
    }
    if (!this.carte || !this.couche || !this.coucheTroncons) return;
    this.couche.clearLayers();
    this.coucheTroncons.clearLayers();
    this.elements = [];
    this.index = [];
    this.carteResultats.set([]);
    const reseau = this.carteReseau();
    if (!reseau) return;
    const bornes = L.latLngBounds([]);
    const departs = new Set<string>();
    const couleursCategorie = new Map<string, string>();

    // Tronçons sous les postes
    for (const t of reseau.troncons) {
      const aerien = (t.type_conducteur ?? '').toLowerCase().startsWith('a');
      const ligne = L.polyline(t.lignes, {
        renderer: this.rendu ?? undefined,
        weight: aerien ? 3 : 2.5,
        opacity: 0.9,
      });
      const resume = this.resumeTroncon(t);
      const element: ElementCarte = {
        genre: 'troncon',
        id: t.id,
        depart: t.nom_feeder ?? '',
        libelle: `${t.nom_noeud_amont ?? '?'} → ${t.nom_noeud_aval ?? '?'}`,
        detail: [aerien ? 'Ligne aérienne' : 'Câble souterrain', t.nom_feeder].filter(Boolean).join(' · '),
        recherche: normaliser([t.nom_troncon, t.nom_noeud_amont, t.nom_noeud_aval, t.nom_feeder].filter(Boolean).join(' ')),
        couleurType: aerien ? COULEUR_AERIEN : COULEUR_SOUTERRAIN,
        couleurCategorie: aerien ? COULEUR_AERIEN : COULEUR_SOUTERRAIN,
        couche: ligne,
        resume,
        km: (t.longueur_m ?? 0) / 1000,
      };
      ligne.bindTooltip(this.echapper(element.libelle), { sticky: true });
      ligne.on('click', (e: L.LeafletMouseEvent) => this.ouvrirFiche(e.latlng, 'troncon', t.id, resume));
      ligne.addTo(this.coucheTroncons);
      bornes.extend(ligne.getBounds());
      if (element.depart) departs.add(element.depart);
      this.elements.push(element);
    }

    // Postes
    for (const n of reseau.postes) {
      const cat = n.categorie ?? '(sans catégorie)';
      if (!couleursCategorie.has(cat)) couleursCategorie.set(cat, COULEURS[couleursCategorie.size % COULEURS.length]);
      const point = L.circleMarker([n.latitude, n.longitude], {
        renderer: this.rendu ?? undefined,
        radius: this.rayonPoste(),
        color: '#ffffff',
        weight: 1,
        fillOpacity: 0.95,
      });
      const resume = this.resumePoste(n, cat);
      const element: ElementCarte = {
        genre: 'noeud',
        id: n.id,
        depart: n.nom_feeder ?? '',
        libelle: n.nom ?? '(sans nom)',
        detail: ['Poste ' + cat, n.nom_feeder].filter(Boolean).join(' · '),
        recherche: normaliser([n.nom, n.nom_feeder, n.station].filter(Boolean).join(' ')),
        couleurType: COULEUR_POSTE,
        couleurCategorie: couleursCategorie.get(cat)!,
        couche: point,
        resume,
        km: 0,
      };
      point.bindTooltip(this.echapper(element.libelle), { direction: 'top' });
      point.on('click', (e: L.LeafletMouseEvent) => this.ouvrirFiche(e.latlng, 'noeud', n.id, resume));
      point.addTo(this.couche);
      // Cadrage sur les tracés quand il y en a : un poste mal géolocalisé ne décentre pas la carte
      if (!reseau.troncons.length) bornes.extend([n.latitude, n.longitude]);
      if (element.depart) departs.add(element.depart);
      this.elements.push(element);
    }
    this.index = this.elements.map((e) => e.recherche);
    this.carteDeparts.set([...departs].sort((a, b) => a.localeCompare(b, 'fr')));
    if (this.departChoisi() && !departs.has(this.departChoisi())) this.departChoisi.set('');
    this.appliquerStyle();
    this.carte.invalidateSize();
    if (!this.departChoisi() && bornes.isValid()) this.carte.fitBounds(bornes.pad(0.05), { maxZoom: 16 });
  }

  /** Couleurs (départ / type / catégorie) et filtre de départ, sans redessiner. */
  appliquerStyle(): void {
    const mode = this.modeCouleur();
    const choix = this.departChoisi();
    const rayon = this.rayonPoste();
    const legende = new Map<string, { couleur: string; nombre: number; ligne?: boolean }>();
    let postes = 0;
    let troncons = 0;
    let km = 0;
    const bornes = L.latLngBounds([]);
    for (const e of this.elements) {
      const visible = !choix || e.depart === choix;
      const couleur =
        mode === 'depart' ? (e.depart ? teinteDepart(e.depart) : '#8a8799') : mode === 'type' ? e.couleurType : e.couleurCategorie;
      if (e.couche instanceof L.CircleMarker) {
        e.couche.setStyle({ fillColor: couleur, fillOpacity: visible ? 0.95 : 0, opacity: visible ? 1 : 0 });
        e.couche.setRadius(rayon);
      } else {
        e.couche.setStyle({ color: couleur, opacity: visible ? 0.9 : 0 });
      }
      e.couche.options.interactive = visible;
      if (!visible) continue;
      if (e.genre === 'noeud') {
        postes++;
        if (choix) bornes.extend((e.couche as L.CircleMarker).getLatLng());
      } else {
        troncons++;
        km += e.km;
        if (choix) bornes.extend((e.couche as L.Polyline).getBounds());
      }
      if (mode !== 'depart') {
        const cle = e.genre === 'troncon' ? e.detail.split(' · ')[0] : mode === 'type' ? 'Postes HTA/BT' : e.detail.split(' · ')[0].replace(/^Poste /, '');
        const l = legende.get(cle) ?? { couleur, nombre: 0, ligne: e.genre === 'troncon' };
        l.nombre++;
        legende.set(cle, l);
      }
    }
    this.carteAffiche.set(this.elements.length ? { postes, troncons, km } : null);
    this.carteLegende.set(
      mode === 'depart'
        ? []
        : [...legende.entries()].map(([categorie, l]) => ({ categorie, couleur: l.couleur, nombre: l.nombre, ligne: l.ligne })),
    );
    if (choix && bornes.isValid() && this.carte) this.carte.fitBounds(bornes.pad(0.08), { maxZoom: 17 });
  }

  changerModeCouleur(mode: ModeCouleur): void {
    this.modeCouleur.set(mode);
    this.appliquerStyle();
  }

  choisirDepart(depart: string): void {
    this.departChoisi.set(depart);
    this.appliquerStyle();
  }

  /** Recherche dans les postes et tronçons affichés (nom, départ, amont / aval). */
  rechercherElement(texte: string): void {
    this.carteRecherche.set(texte);
    const t = normaliser(texte.trim());
    if (t.length < 2) {
      this.carteResultats.set([]);
      return;
    }
    const trouves: { index: number; libelle: string; detail: string }[] = [];
    // Postes d'abord, puis tronçons
    for (const genre of ['noeud', 'troncon'] as const) {
      for (let i = 0; i < this.index.length && trouves.length < 30; i++) {
        if (this.elements[i].genre === genre && this.index[i].includes(t)) {
          trouves.push({ index: i, libelle: this.elements[i].libelle, detail: this.elements[i].detail });
        }
      }
    }
    this.carteResultats.set(trouves);
  }

  allerA(index: number): void {
    const e = this.elements[index];
    if (!e || !this.carte) return;
    if (this.departChoisi() && e.depart !== this.departChoisi()) this.choisirDepart('');
    const position =
      e.couche instanceof L.CircleMarker ? e.couche.getLatLng() : (e.couche as L.Polyline).getBounds().getCenter();
    if (e.couche instanceof L.CircleMarker) this.carte.setView(position, 17);
    else this.carte.fitBounds((e.couche as L.Polyline).getBounds(), { maxZoom: 17 });
    this.carteRecherche.set('');
    this.carteResultats.set([]);
    this.ouvrirFiche(position, e.genre, e.id, e.resume);
  }

  /** Postes plus petits en vue d'ensemble, plus gros de près (lisibilité comme la carte autonome). */
  private rayonPoste(): number {
    const zoom = this.carte?.getZoom() ?? 12;
    return zoom <= 11 ? 3 : zoom <= 13 ? 4 : zoom <= 15 ? 5 : 6;
  }

  private resumePoste(n: PosteCarteSig, cat: string): string {
    return [
      `<strong>${this.echapper(n.nom ?? '(sans nom)')}</strong>`,
      `Catégorie : ${this.echapper(cat)}`,
      n.nom_feeder ? `Départ : ${this.echapper(n.nom_feeder)}` : '',
      n.station ? `Poste source : ${this.echapper(n.station)}` : '',
    ]
      .filter(Boolean)
      .join('<br>');
  }

  private resumeTroncon(t: TronconCarteSig): string {
    return [
      `<strong>${this.echapper(t.nom_feeder ?? '(départ inconnu)')}</strong>`,
      `${this.echapper(t.nom_noeud_amont ?? '?')} → ${this.echapper(t.nom_noeud_aval ?? '?')}`,
      t.type_conducteur ? this.echapper(t.type_conducteur) + (t.section ? ` · ${this.echapper(t.section)} mm²` : '') : '',
      t.longueur_m !== null ? `${Math.round(t.longueur_m).toLocaleString('fr-FR')} m` : '',
    ]
      .filter(Boolean)
      .join('<br>');
  }

  /** Bulle : résumé tout de suite, puis la fiche complète (attributs ArcGIS) chargée à la demande. */
  private ouvrirFiche(position: L.LatLng, genre: 'noeud' | 'troncon', id: number, resume: string): void {
    if (!this.carte) return;
    const div = document.createElement('div');
    div.className = 'fiche-sig';
    div.innerHTML = `${resume}<p class="fiche-sig__attente">Chargement de la fiche…</p>`;
    const bulle = L.popup({ maxWidth: 420, minWidth: 320 }).setLatLng(position).setContent(div).openOn(this.carte);
    this.sig.fiche(genre, id).subscribe({
      next: (f) => {
        const lignes = Object.entries(f.attributs);
        div.innerHTML =
          resume +
          (lignes.length
            ? `<table>${lignes.map(([k, v]) => `<tr><td>${this.echapper(k)}</td><td>${this.echapper(v)}</td></tr>`).join('')}</table>`
            : '<p class="fiche-sig__attente">Pas de fiche détaillée (élément repris de SIR v1).</p>');
        // La bulle s'agrandit : recalcul de sa taille et recadrage de la carte
        bulle.update();
      },
      error: () => {
        div.querySelector('.fiche-sig__attente')?.remove();
      },
    });
  }

  private echapper(texte: string): string {
    return texte.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
  }
}
