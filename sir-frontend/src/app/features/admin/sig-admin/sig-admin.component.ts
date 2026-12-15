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

const COULEUR_SOUTERRAIN = '#1971c2';
const COULEUR_AERIEN = '#212529';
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
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '© OpenStreetMap',
    }).addTo(this.carte);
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
    const reseau = this.carteReseau();
    if (!reseau) return;
    const bornes = L.latLngBounds([]);

    // Tronçons : souterrain / aérien, sous les postes
    const types = new Map<string, number>();
    for (const t of reseau.troncons) {
      const aerien = (t.type_conducteur ?? '').toLowerCase().startsWith('a');
      const cle = aerien ? 'Ligne aérienne' : 'Câble souterrain';
      types.set(cle, (types.get(cle) ?? 0) + 1);
      const ligne = L.polyline(t.lignes, {
        renderer: this.rendu ?? undefined,
        color: aerien ? COULEUR_AERIEN : COULEUR_SOUTERRAIN,
        weight: aerien ? 3 : 2.5,
        opacity: 0.9,
      });
      ligne.bindTooltip(this.echapper(`${t.nom_noeud_amont ?? '?'} → ${t.nom_noeud_aval ?? '?'}`), { sticky: true });
      ligne.on('click', (e: L.LeafletMouseEvent) => this.ouvrirFiche(e.latlng, 'troncon', t.id, this.resumeTroncon(t)));
      ligne.addTo(this.coucheTroncons);
      bornes.extend(ligne.getBounds());
    }

    // Postes par catégorie
    const couleurs = new Map<string, string>();
    const comptes = new Map<string, number>();
    for (const n of reseau.postes) {
      const cat = n.categorie ?? '(sans catégorie)';
      if (!couleurs.has(cat)) couleurs.set(cat, COULEURS[couleurs.size % COULEURS.length]);
      comptes.set(cat, (comptes.get(cat) ?? 0) + 1);
      const point = L.circleMarker([n.latitude, n.longitude], {
        renderer: this.rendu ?? undefined,
        radius: 5,
        color: '#ffffff',
        weight: 1,
        fillColor: couleurs.get(cat),
        fillOpacity: 0.95,
      });
      point.bindTooltip(this.echapper(n.nom ?? '(sans nom)'), { direction: 'top' });
      point.on('click', (e: L.LeafletMouseEvent) => this.ouvrirFiche(e.latlng, 'noeud', n.id, this.resumePoste(n, cat)));
      point.addTo(this.couche);
      // Cadrage sur les tracés quand il y en a : un poste mal géolocalisé ne décentre pas la carte
      if (!reseau.troncons.length) bornes.extend([n.latitude, n.longitude]);
    }
    this.carteLegende.set([
      ...[...types.entries()].map(([categorie, nombre]) => ({
        categorie,
        nombre,
        couleur: categorie === 'Ligne aérienne' ? COULEUR_AERIEN : COULEUR_SOUTERRAIN,
        ligne: true,
      })),
      ...[...couleurs.entries()].map(([categorie, couleur]) => ({ categorie, couleur, nombre: comptes.get(categorie) ?? 0 })),
    ]);
    this.carte.invalidateSize();
    if (bornes.isValid()) this.carte.fitBounds(bornes.pad(0.05), { maxZoom: 16 });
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
