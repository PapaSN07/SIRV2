import { DecimalPipe } from '@angular/common';
import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { Subject, debounceTime, distinctUntilChanged, switchMap, of, catchError } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { AuthService } from '../../../core/auth/auth.service';
import { ReferentielService } from '../../referentiel/services/referentiel.service';
import {
  BrouillonDonnees,
  BrouillonInterruptionRequest,
  PosteSaisi,
} from '../../../shared/models/interruption.models';
import { ReferentielItem } from '../../../shared/models/referentiel.models';
import { Feeder, Poste, PosteSource, ServiceExploitation, SousFeeder } from '../../../shared/models/reseau.models';
import { BreadcrumbItem, PageHeaderComponent } from '../../../shared/ui/page-header/page-header.component';
import { SchemaSelectionComponent } from '../../schemas-unifilaires/schema-selection/schema-selection.component';
import { InterruptionDistributionService } from '../services/interruption-distribution.service';
import { ReseauDistributionService } from '../services/reseau-distribution.service';

/** Une ligne « Jusqu'au poste impacté » ; une ligne de plus par tronçon (postes en T). */
interface Troncon {
  cle: number;
  recherche: string;
  resultats: PosteSaisi[];
  poste: PosteSaisi | null;
}

type Complement =
  | 'cause_id'
  | 'siege_id'
  | 'signalisation_id'
  | 'type_end_id'
  | 'type_reseau_id'
  | 'entreprise_id'
  | 'prestataire_id';

const pad = (n: number): string => String(n).padStart(2, '0');

function aujourdHui(d = new Date()): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function heureActuelle(d = new Date()): string {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function versPosteSaisi(p: Poste): PosteSaisi {
  return {
    id: p.id,
    code: p.code,
    libelle: p.libelle,
    nombre_clients: p.nombre_clients,
    feeder_libelle: p.feeder_libelle ?? null,
  };
}

/**
 * Saisie rapide d'une interruption (demande SENELEC du 03/12/2026) : tout dans une seule fenêtre —
 * départ et feeder, postes impactés (jusqu'au poste, tronçons, schéma unifilaire), nature, date et
 * heure du moment. La classification (cause, siège, signalisation) peut attendre la clôture.
 * « Brouillon » range la saisie dans l'onglet Brouillons de la liste pendant 48 heures.
 */
@Component({
  selector: 'sir-saisie-rapide',
  standalone: true,
  imports: [ReactiveFormsModule, RouterLink, PageHeaderComponent, SchemaSelectionComponent, DecimalPipe],
  templateUrl: './saisie-rapide.component.html',
  styleUrl: './saisie-rapide.component.scss',
})
export class SaisieRapideComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly interruptions = inject(InterruptionDistributionService);
  private readonly reseau = inject(ReseauDistributionService);
  private readonly referentiel = inject(ReferentielService);
  private readonly auth = inject(AuthService);

  readonly breadcrumbs: BreadcrumbItem[] = [
    { label: 'Interruptions', route: '/interruptions/distribution' },
    { label: 'Nouvelle interruption' },
  ];

  readonly isRegionalScope = computed(() => this.auth.isExactRole('BCC') || this.auth.isExactRole('BRC'));
  readonly regionId = signal<number | null>(null);

  // Réseau
  readonly postesSources = signal<PosteSource[]>([]);
  readonly feeders = signal<Feeder[]>([]);
  readonly sousFeeders = signal<SousFeeder[]>([]);
  readonly services = signal<ServiceExploitation[]>([]);
  readonly serviceId = signal<number | null>(null);
  readonly serviceFeederId = signal<number | null>(null);
  readonly serviceEnAttente = signal<ServiceExploitation | null>(null);
  readonly serviceLibelle = computed(() => {
    const id = this.serviceId();
    if (id === null) return null;
    return (
      this.services().find((s) => s.id === id)?.libelle ??
      this.feeders().find((f) => f.service_id === id)?.service_libelle ??
      `Service ${id}`
    );
  });
  readonly serviceDansListe = computed(() => this.services().some((s) => s.id === this.serviceId()));
  /** Interruption Régions (service régional, ou saisie BRC) : postes impactés facultatifs. */
  readonly postesFacultatifs = computed(() => {
    if (this.auth.isExactRole('BRC')) return true;
    const service = this.services().find((s) => s.id === this.serviceId());
    return estRegions(service?.region_libelle);
  });
  /** Origine du service proposé : feeder, postes du feeder (feeder sans service) ou choix de l'opérateur. */
  readonly serviceOrigine = signal<'feeder' | 'postes' | 'choix' | null>(null);
  // Service envoyé dès qu'il diffère de celui du feeder, y compris quand le feeder n'en a pas (Régions)
  readonly serviceModifie = computed(
    () => this.serviceId() !== null && this.serviceId() !== this.serviceFeederId(),
  );

  // Postes impactés
  readonly postesFeeder = signal<PosteSaisi[]>([]);
  readonly chargementPostes = signal(false);
  /** Postes retenus (cochés), dans l'ordre où ils ont été ajoutés. */
  readonly retenus = signal<ReadonlyMap<number, PosteSaisi>>(new Map());
  readonly filtre = signal('');
  readonly troncons = signal<Troncon[]>([{ cle: 1, recherche: '', resultats: [], poste: null }]);
  readonly schemaOuvert = signal<{ posteCible: number | null } | null>(null);
  private prochaineCle = 2;
  private readonly recherche$ = new Subject<{ cle: number; q: string }>();

  /** Liste affichée : postes du feeder puis postes d'autres feeders retenus. */
  readonly lignes = computed(() => {
    const retenus = this.retenus();
    const feeder = this.postesFeeder();
    const ids = new Set(feeder.map((p) => p.id));
    const autres = [...retenus.values()].filter((p) => !ids.has(p.id));
    const q = this.filtre().trim().toLowerCase();
    return [...autres.map((p) => ({ poste: p, autre: true })), ...feeder.map((p) => ({ poste: p, autre: false }))]
      .filter(
        ({ poste }) =>
          !q || poste.libelle.toLowerCase().includes(q) || (poste.code ?? '').toLowerCase().includes(q),
      )
      .map((l) => ({ ...l, coche: retenus.has(l.poste.id) }));
  });
  readonly nombreRetenus = computed(() => this.retenus().size);
  readonly clientsRetenus = computed(() =>
    [...this.retenus().values()].reduce((s, p) => s + (p.nombre_clients ?? 0), 0),
  );

  // Référentiels
  readonly natures = signal<ReferentielItem[]>([]);
  readonly causes = signal<ReferentielItem[]>([]);
  readonly sieges = signal<ReferentielItem[]>([]);
  readonly signalisations = signal<ReferentielItem[]>([]);
  readonly typesEnd = signal<ReferentielItem[]>([]);
  readonly typesReseau = signal<ReferentielItem[]>([]);
  readonly entreprises = signal<ReferentielItem[]>([]);
  readonly prestataires = signal<ReferentielItem[]>([]);

  readonly form = this.fb.nonNullable.group({
    poste_source_id: [0],
    feeder_id: [0],
    sous_feeder_id: [0],
    nature_id: [0],
    date: [aujourdHui()],
    heure: [heureActuelle()],
    suivi_incident: [false],
    cause_id: [0],
    siege_id: [0],
    signalisation_id: [0],
    type_end_id: [0],
    type_reseau_id: [0],
    entreprise_id: [0],
    prestataire_id: [0],
    puissance_coupee_mw: [null as number | null],
    tension_kv: [null as number | null],
    nombre_clients_mt: [null as number | null],
    nombre_clients_bt: [null as number | null],
    is_force_majeure: [false],
    has_extension_bt: [false],
    observations: [''],
  });

  private readonly natureId = signal(0);
  /** Le workflow opérationnel ne concerne que les défauts permanents (demande du 03/12/2026). */
  readonly naturePermanente = computed(() => {
    const nature = this.natures().find((n) => n.id === this.natureId());
    return nature ? (nature.code ?? '').toUpperCase() === 'PERMANENT' : null;
  });

  readonly brouillonId = signal<number | null>(null);
  readonly brouillonSaisiPar = signal<string | null>(null);
  readonly envoi = signal<'soumission' | 'brouillon' | null>(null);
  readonly erreur = signal<string | null>(null);
  readonly manquants = signal<string[]>([]);
  /** Valeurs d'un brouillon à appliquer au fil du chargement des listes (poste source → feeder → sous-feeder). */
  private aRestaurer: BrouillonDonnees | null = null;

  constructor() {
    this.form.controls.poste_source_id.valueChanges.pipe(takeUntilDestroyed()).subscribe((id) => this.surPosteSource(id));
    this.form.controls.feeder_id.valueChanges.pipe(takeUntilDestroyed()).subscribe((id) => this.surFeeder(id));
    this.form.controls.nature_id.valueChanges.pipe(takeUntilDestroyed()).subscribe((id) => this.natureId.set(id));
    this.recherche$
      .pipe(
        debounceTime(250),
        distinctUntilChanged((a, b) => a.cle === b.cle && a.q === b.q),
        switchMap(({ cle, q }) => {
          if (q.trim().length < 2) return of({ cle, postes: [] as PosteSaisi[] });
          return this.reseau.listPostes({ page: 1, page_size: 10, q: q.trim() }).pipe(
            switchMap((res) => of({ cle, postes: res.items.map(versPosteSaisi) })),
            catchError(() => of({ cle, postes: [] as PosteSaisi[] })),
          );
        }),
        takeUntilDestroyed(),
      )
      .subscribe(({ cle, postes }) => this.afficherResultats(cle, postes));
  }

  ngOnInit(): void {
    this.chargerReferentiel('natures', this.natures);
    this.chargerReferentiel('causes', this.causes, 'distribution');
    this.chargerReferentiel('sieges', this.sieges, 'distribution');
    this.chargerReferentiel('signalisations', this.signalisations, 'distribution');
    this.chargerReferentiel('types_end', this.typesEnd);
    this.chargerReferentiel('types_reseaux', this.typesReseau);
    this.chargerReferentiel('entreprises', this.entreprises);
    this.chargerReferentiel('prestataires', this.prestataires);

    const brouillon = Number(this.route.snapshot.queryParamMap.get('brouillon')) || null;
    const demarrer = (): void => {
      if (brouillon) this.ouvrirBrouillon(brouillon);
      this.chargerPerimetre();
    };
    if (this.auth.currentUser()) demarrer();
    else this.auth.fetchMe().subscribe({ next: demarrer, error: (e: Error) => this.erreur.set(e.message) });
  }

  // --- Réseau --------------------------------------------------------------------------

  private chargerPerimetre(): void {
    const region = this.isRegionalScope() ? (this.auth.currentUser()?.service_id ?? null) : null;
    if (this.isRegionalScope() && region === null) {
      this.erreur.set('Périmètre régional non configuré : déconnectez-vous puis reconnectez-vous.');
      return;
    }
    this.regionId.set(region);
    this.reseau.listServicesExploitation(region).subscribe({
      next: (items) => this.services.set(items),
      error: () => this.services.set([]),
    });
    this.reseau.listPostesSources({ page: 1, page_size: 500, ...(region ? { region_id: region } : {}) }).subscribe({
      next: (res) => {
        this.postesSources.set(res.items);
        const voulu = this.aRestaurer?.poste_source_id;
        if (voulu && res.items.some((p) => p.id === voulu)) this.form.controls.poste_source_id.setValue(voulu);
        else if (res.items.length === 1) this.form.controls.poste_source_id.setValue(res.items[0].id);
      },
      error: (e: Error) => this.erreur.set(e.message),
    });
  }

  private surPosteSource(id: number): void {
    this.feeders.set([]);
    this.sousFeeders.set([]);
    this.postesFeeder.set([]);
    this.form.controls.feeder_id.setValue(0, { emitEvent: false });
    this.form.controls.sous_feeder_id.setValue(0, { emitEvent: false });
    this.serviceId.set(null);
    this.serviceFeederId.set(null);
    this.serviceOrigine.set(null);
    if (id < 1) return;
    this.reseau.listFeeders({ page: 1, page_size: 500, poste_source_id: id }).subscribe({
      next: (res) => {
        this.feeders.set(res.items);
        const voulu = this.aRestaurer?.feeder_id;
        if (voulu && res.items.some((f) => f.id === voulu)) this.form.controls.feeder_id.setValue(voulu);
        else if (res.items.length === 1) this.form.controls.feeder_id.setValue(res.items[0].id);
      },
      error: (e: Error) => this.erreur.set(e.message),
    });
  }

  private surFeeder(id: number): void {
    this.sousFeeders.set([]);
    this.postesFeeder.set([]);
    this.form.controls.sous_feeder_id.setValue(0, { emitEvent: false });
    if (id < 1) {
      this.serviceId.set(null);
      this.serviceFeederId.set(null);
      return;
    }
    const feeder = this.feeders().find((f) => f.id === id) ?? null;
    const restaure = this.aRestaurer;
    this.serviceFeederId.set(feeder?.service_id ?? null);
    this.serviceId.set(restaure?.service_id ?? feeder?.service_id ?? null);
    this.serviceOrigine.set(restaure?.service_id ? 'choix' : feeder?.service_id ? 'feeder' : null);
    if (feeder?.tension_kv !== null && feeder?.tension_kv !== undefined && !restaure) {
      this.form.controls.tension_kv.setValue(feeder.tension_kv);
    }
    this.reseau.listSousFeeders({ page: 1, page_size: 500, feeder_id: id }).subscribe({
      next: (res) => {
        this.sousFeeders.set(res.items);
        const voulu = restaure?.sous_feeder_id;
        if (voulu && res.items.some((s) => s.id === voulu)) this.form.controls.sous_feeder_id.setValue(voulu);
        else if (res.items.length === 1) this.form.controls.sous_feeder_id.setValue(res.items[0].id);
        this.aRestaurer = null;
      },
      error: () => (this.aRestaurer = null),
    });
    this.chargementPostes.set(true);
    this.reseau.listPostes({ page: 1, page_size: 500, feeder_id: id }).subscribe({
      next: (res) => {
        this.postesFeeder.set(res.items.map(versPosteSaisi));
        this.chargementPostes.set(false);
        // Feeder sans service (fréquent en Régions) : service le plus fréquent de ses postes
        if (this.serviceId() === null && this.form.controls.feeder_id.value === id) {
          const service = serviceMajoritaire(res.items);
          if (service !== null) {
            this.serviceId.set(service);
            this.serviceOrigine.set('postes');
          }
        }
      },
      error: (e: Error) => {
        this.erreur.set(e.message);
        this.chargementPostes.set(false);
      },
    });
  }

  /** Autre service : la liste revient à la valeur courante tant que ce n'est pas confirmé. */
  onServiceSelect(event: Event): void {
    const select = event.target as HTMLSelectElement;
    const id = Number(select.value) || null;
    select.value = String(this.serviceId() ?? '');
    if (id === null || id === this.serviceId()) return;
    const service = this.services().find((s) => s.id === id);
    if (!service) return;
    // Feeder sans service : choix direct ; sinon confirmation (départ partagé)
    if (this.serviceFeederId() === null) {
      this.serviceId.set(service.id);
      this.serviceOrigine.set('choix');
      select.value = String(service.id);
    } else {
      this.serviceEnAttente.set(service);
    }
  }

  confirmerService(): void {
    const s = this.serviceEnAttente();
    if (s) {
      this.serviceId.set(s.id);
      this.serviceOrigine.set('choix');
    }
    this.serviceEnAttente.set(null);
  }

  annulerService(): void {
    this.serviceEnAttente.set(null);
  }

  // --- Postes impactés -----------------------------------------------------------------

  basculer(poste: PosteSaisi, coche: boolean): void {
    const retenus = new Map(this.retenus());
    if (coche) retenus.set(poste.id, poste);
    else retenus.delete(poste.id);
    this.retenus.set(retenus);
  }

  ajouterPostes(postes: PosteSaisi[]): void {
    const retenus = new Map(this.retenus());
    for (const p of postes) if (!retenus.has(p.id)) retenus.set(p.id, p);
    this.retenus.set(retenus);
  }

  toutCocher(): void {
    this.ajouterPostes(this.postesFeeder());
  }

  toutDecocher(): void {
    this.retenus.set(new Map());
    this.troncons.update((t) => t.map((x) => ({ ...x, poste: null, recherche: '' })));
  }

  onFiltre(event: Event): void {
    this.filtre.set((event.target as HTMLInputElement).value);
  }

  onRechercheTroncon(cle: number, event: Event): void {
    const q = (event.target as HTMLInputElement).value;
    this.troncons.update((t) => t.map((x) => (x.cle === cle ? { ...x, recherche: q, poste: null } : x)));
    // Postes du feeder d'abord (immédiat), puis tout le réseau (au-delà de 2 lettres)
    const local = this.filtrerFeeder(q);
    this.afficherResultats(cle, local);
    this.recherche$.next({ cle, q });
  }

  private filtrerFeeder(q: string): PosteSaisi[] {
    const t = q.trim().toLowerCase();
    if (!t) return [];
    return this.postesFeeder()
      .filter((p) => p.libelle.toLowerCase().includes(t) || (p.code ?? '').toLowerCase().includes(t))
      .slice(0, 8);
  }

  private afficherResultats(cle: number, distants: PosteSaisi[]): void {
    this.troncons.update((t) =>
      t.map((x) => {
        if (x.cle !== cle) return x;
        const local = this.filtrerFeeder(x.recherche);
        const ids = new Set(local.map((p) => p.id));
        return { ...x, resultats: [...local, ...distants.filter((p) => !ids.has(p.id))].slice(0, 10) };
      }),
    );
  }

  choisirPosteTroncon(cle: number, poste: PosteSaisi): void {
    this.troncons.update((t) =>
      t.map((x) => (x.cle === cle ? { ...x, poste, recherche: poste.libelle, resultats: [] } : x)),
    );
    this.ajouterPostes([poste]);
  }

  ajouterTroncon(): void {
    this.troncons.update((t) => [...t, { cle: this.prochaineCle++, recherche: '', resultats: [], poste: null }]);
  }

  retirerTroncon(cle: number): void {
    this.troncons.update((t) => (t.length > 1 ? t.filter((x) => x.cle !== cle) : t));
  }

  ouvrirSchema(troncon: Troncon | null): void {
    this.schemaOuvert.set({ posteCible: troncon?.poste?.id ?? null });
  }

  surPostesDuSchema(postes: PosteSaisi[]): void {
    // Le schéma ne connaît pas les clients : on reprend ceux du feeder quand le poste y est
    const parId = new Map(this.postesFeeder().map((p) => [p.id, p]));
    this.ajouterPostes(postes.map((p) => parId.get(p.id) ?? p));
    this.schemaOuvert.set(null);
  }

  readonly retenusIds = computed(() => [...this.retenus().keys()]);

  // --- Envoi ---------------------------------------------------------------------------

  private dateApparition(): string | null {
    const { date, heure } = this.form.getRawValue();
    if (!date || !heure) return null;
    const d = new Date(`${date}T${heure}`);
    return Number.isNaN(d.getTime()) ? null : d.toISOString();
  }

  private controleSaisie(): { id: string; libelle: string }[] {
    const v = this.form.getRawValue();
    const manque: { id: string; libelle: string; vide: boolean }[] = [
      { id: 'sr-poste-source', libelle: 'Départ (poste source)', vide: v.poste_source_id < 1 },
      { id: 'sr-feeder', libelle: 'Feeder', vide: v.feeder_id < 1 },
      { id: 'sr-sous-feeder', libelle: 'Sous-feeder', vide: this.sousFeeders().length > 0 && v.sous_feeder_id < 1 },
      { id: 'sr-service', libelle: 'Service', vide: v.feeder_id >= 1 && this.serviceId() === null },
      // Régions : les postes impactés ne sont pas saisis (pratique SIR v1) — facultatifs
      { id: 'sr-postes', libelle: 'Postes impactés (au moins un)', vide: !this.postesFacultatifs() && this.retenus().size === 0 },
      { id: 'sr-nature', libelle: 'Nature', vide: v.nature_id < 1 },
      { id: 'sr-date', libelle: "Date et heure d'apparition", vide: this.dateApparition() === null },
    ];
    return manque.filter((m) => m.vide);
  }

  soumettre(): void {
    if (this.envoi()) return;
    const manque = this.controleSaisie();
    this.manquants.set(manque.map((m) => m.libelle));
    if (manque.length) {
      const champ = document.getElementById(manque[0].id);
      champ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      champ?.focus({ preventScroll: true });
      return;
    }
    const v = this.form.getRawValue();
    const facultatif = (n: number): number | null => (n >= 1 ? n : null);
    this.envoi.set('soumission');
    this.erreur.set(null);
    this.interruptions
      .create({
        date_apparition: this.dateApparition()!,
        region_id: this.regionId(),
        poste_source_id: v.poste_source_id,
        feeder_id: v.feeder_id,
        sous_feeder_id: facultatif(v.sous_feeder_id),
        service_id: this.serviceModifie() ? this.serviceId() : null,
        nature_id: v.nature_id,
        cause_id: facultatif(v.cause_id),
        siege_id: facultatif(v.siege_id),
        signalisation_id: facultatif(v.signalisation_id),
        type_end_id: facultatif(v.type_end_id),
        type_reseau_id: facultatif(v.type_reseau_id),
        entreprise_id: facultatif(v.entreprise_id),
        prestataire_id: facultatif(v.prestataire_id),
        puissance_coupee_mw: v.puissance_coupee_mw,
        tension_kv: v.tension_kv,
        nombre_clients_mt: v.nombre_clients_mt,
        nombre_clients_bt: v.nombre_clients_bt,
        is_force_majeure: v.is_force_majeure,
        has_extension_bt: v.has_extension_bt,
        observations: v.observations.trim() || null,
        poste_ids: this.retenusIds(),
        suivi_incident: v.suivi_incident,
        brouillon_id: this.brouillonId(),
      })
      .subscribe({
        next: (cree) => void this.router.navigate(['/interruptions/distribution', cree.id]),
        error: (e: Error) => {
          this.erreur.set(e.message);
          this.envoi.set(null);
        },
      });
  }

  enregistrerBrouillon(): void {
    if (this.envoi()) return;
    const v = this.form.getRawValue();
    const complements: Record<string, string | number | boolean | null> = {
      cause_id: v.cause_id,
      siege_id: v.siege_id,
      signalisation_id: v.signalisation_id,
      type_end_id: v.type_end_id,
      type_reseau_id: v.type_reseau_id,
      entreprise_id: v.entreprise_id,
      prestataire_id: v.prestataire_id,
      puissance_coupee_mw: v.puissance_coupee_mw,
      tension_kv: v.tension_kv,
      nombre_clients_mt: v.nombre_clients_mt,
      nombre_clients_bt: v.nombre_clients_bt,
      is_force_majeure: v.is_force_majeure,
      has_extension_bt: v.has_extension_bt,
      observations: v.observations,
    };
    const corps: BrouillonInterruptionRequest = {
      feeder_id: v.feeder_id >= 1 ? v.feeder_id : null,
      date_apparition: this.dateApparition(),
      nombre_postes: this.retenus().size,
      donnees: {
        poste_source_id: v.poste_source_id,
        feeder_id: v.feeder_id,
        sous_feeder_id: v.sous_feeder_id,
        service_id: this.serviceModifie() ? this.serviceId() : null,
        postes: [...this.retenus().values()],
        nature_id: v.nature_id,
        date: v.date,
        heure: v.heure,
        suivi_incident: v.suivi_incident,
        complements,
      },
    };
    this.envoi.set('brouillon');
    this.erreur.set(null);
    this.interruptions.enregistrerBrouillon(corps, this.brouillonId()).subscribe({
      next: () =>
        void this.router.navigate(['/interruptions/distribution'], { queryParams: { onglet: 'brouillons' } }),
      error: (e: Error) => {
        this.erreur.set(e.message);
        this.envoi.set(null);
      },
    });
  }

  private ouvrirBrouillon(id: number): void {
    this.interruptions.obtenirBrouillon(id).subscribe({
      next: (b) => {
        this.brouillonId.set(b.id);
        this.brouillonSaisiPar.set(b.saisi_par);
        const d = b.donnees;
        this.aRestaurer = d;
        const c = d.complements ?? {};
        const nombre = (k: Complement): number => Number(c[k] ?? 0) || 0;
        this.form.patchValue(
          {
            nature_id: d.nature_id ?? 0,
            date: d.date ?? aujourdHui(),
            heure: d.heure ?? heureActuelle(),
            suivi_incident: !!d.suivi_incident,
            cause_id: nombre('cause_id'),
            siege_id: nombre('siege_id'),
            signalisation_id: nombre('signalisation_id'),
            type_end_id: nombre('type_end_id'),
            type_reseau_id: nombre('type_reseau_id'),
            entreprise_id: nombre('entreprise_id'),
            prestataire_id: nombre('prestataire_id'),
            puissance_coupee_mw: (c['puissance_coupee_mw'] as number | null) ?? null,
            tension_kv: (c['tension_kv'] as number | null) ?? null,
            nombre_clients_mt: (c['nombre_clients_mt'] as number | null) ?? null,
            nombre_clients_bt: (c['nombre_clients_bt'] as number | null) ?? null,
            is_force_majeure: !!c['is_force_majeure'],
            has_extension_bt: !!c['has_extension_bt'],
            observations: String(c['observations'] ?? ''),
          },
          { emitEvent: false },
        );
        this.natureId.set(d.nature_id ?? 0);
        this.ajouterPostes(d.postes ?? []);
        // Postes sources déjà chargés : on rejoue la cascade réseau
        const ps = d.poste_source_id;
        if (ps && this.postesSources().some((p) => p.id === ps)) this.form.controls.poste_source_id.setValue(ps);
      },
      error: (e: Error) => this.erreur.set(e.message),
    });
  }

  /** Date et heure de l'instant (bouton « Maintenant »). */
  maintenant(): void {
    this.form.patchValue({ date: aujourdHui(), heure: heureActuelle() });
  }

  private chargerReferentiel(
    ressource:
      | 'natures'
      | 'causes'
      | 'sieges'
      | 'signalisations'
      | 'types_end'
      | 'types_reseaux'
      | 'entreprises'
      | 'prestataires',
    cible: ReturnType<typeof signal<ReferentielItem[]>>,
    typeReseau?: 'distribution',
  ): void {
    this.referentiel.list(ressource, { page: 1, page_size: 100, type_reseau: typeReseau }).subscribe({
      next: (res) => cible.set(res.items),
      error: () => {},
    });
  }
}

/** « Régions » (et non Dakar), quelle que soit la casse ou l'accent. */
function estRegions(libelle: string | null | undefined): boolean {
  const t = (libelle ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().toUpperCase();
  return t === 'REGIONS' || t === 'REGION';
}

/** Service le plus fréquent parmi les postes (null si aucun poste n'en a). */
function serviceMajoritaire(postes: Poste[]): number | null {
  const compte = new Map<number, number>();
  for (const p of postes) if (p.service_id !== null) compte.set(p.service_id, (compte.get(p.service_id) ?? 0) + 1);
  let meilleur: number | null = null;
  let max = 0;
  for (const [id, n] of compte) {
    if (n > max) {
      meilleur = id;
      max = n;
    }
  }
  return meilleur;
}
