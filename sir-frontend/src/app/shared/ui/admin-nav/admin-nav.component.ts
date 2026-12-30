import { Component, Input, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { AuthService } from '../../../core/auth/auth.service';
import { FONCTIONNALITES } from '../../../core/config/fonctionnalites';

export interface AdminTab {
  route: string;
  label: string;
  icon: string;
  exact?: boolean;
}

/**
 * Sous-menu de l'Administration : mêmes onglets sur toutes les pages (selon les droits du compte),
 * l'onglet de la page affichée est en surbrillance.
 */
@Component({
  selector: 'sir-admin-nav',
  standalone: true,
  imports: [RouterLink, RouterLinkActive],
  template: `
    <nav class="sir-tabs" aria-label="Administration">
      @for (tab of tabs(); track tab.route) {
        <a
          class="sir-tab"
          [routerLink]="tab.route"
          routerLinkActive="sir-tab--active"
          [routerLinkActiveOptions]="{ exact: tab.exact ?? false }"
          ariaCurrentWhenActive="page"
        >
          <span class="material-symbols-outlined" aria-hidden="true">{{ tab.icon }}</span>
          {{ tab.label }}
        </a>
      }
    </nav>
  `,
})
export class AdminNavComponent {
  private readonly auth = inject(AuthService);

  /** Entrées conservées pour compatibilité : les onglets suivent désormais les droits du compte. */
  @Input() showReferentiel = true;
  @Input() showReseauDist = true;
  @Input() showReseauTrans = true;
  @Input() showUsers = true;
  @Input() showAdvanced = true;

  readonly tabs = computed<AdminTab[]>(() => {
    this.auth.currentUser();
    return ongletsAdministration(this.auth);
  });
}

/**
 * Onglets de l'Administration selon les droits du compte (Référentiels a sa propre entrée dans le menu
 * latéral depuis le 30/12/2026). Le menu latéral ouvre le premier onglet.
 */
export function ongletsAdministration(auth: AuthService): AdminTab[] {
    const tabs: AdminTab[] = [];
  if (auth.hasRole('ADMIN_SCR', 'BCC', 'BRC', 'ADMIN_SAQS', 'SUPERVISEUR') || auth.hasPermission('reseau:read')) {
    tabs.push({ route: '/admin/reseau/distribution', label: 'Réseau distribution', icon: 'lan' });
  }
  if (auth.hasRole('ADMIN_SCR', 'BCC', 'BRC', 'ADMIN_SAQS', 'SUPERVISEUR') || auth.hasPermission('reseau:read')) {
    tabs.push({ route: '/admin/sig', label: 'SIG', icon: 'hub' });
  }
  if (auth.hasRole('ADMIN_SCR', 'BCC', 'BRC', 'ADMIN_SAQS', 'SUPERVISEUR')) {
    tabs.push({ route: '/admin/schemas-unifilaires', label: 'Schémas unifilaires', icon: 'account_tree' });
  }
  if (FONCTIONNALITES.transport && auth.hasRole('ADMIN_DISPATCHING', 'DISPATCHER', 'ADMIN_SAQS')) {
    tabs.push({ route: '/admin/reseau/transport', label: 'Réseau transport', icon: 'electric_bolt' });
  }
  if (auth.hasRole('ADMIN_SCR', 'ADMIN_SAQS')) {
    tabs.push({ route: '/admin/objectifs', label: 'Objectifs', icon: 'flag' });
  }
  if (auth.hasRole('ADMIN_SCR', 'ADMIN_DISPATCHING') || auth.hasPermission('admin_utilisateurs:read')) {
    tabs.push({ route: '/admin/utilisateurs', label: 'Utilisateurs', icon: 'group', exact: true });
  }
  if (auth.hasPermission('admin_roles:read') || auth.hasRole('ADMIN_SCR', 'ADMIN_DISPATCHING')) {
    tabs.push({ route: '/admin/roles', label: 'Rôles et droits', icon: 'admin_panel_settings' });
  }
  if (auth.hasRole('ADMIN_SCR', 'ADMIN_DISPATCHING')) {
    tabs.push(
      { route: '/admin/audit-log', label: 'Journal', icon: 'history' },
      { route: '/admin/settings', label: 'Paramètres', icon: 'settings' },
    );
  }
  return tabs;
}
