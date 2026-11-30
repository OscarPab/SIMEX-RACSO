// SIMEX-RACSO: Generador cinematico Monte Carlo (Toy MC, C++17 + MPI)
// Soporta perfil Gaussiano (mode=0) y Voigtiano = Breit-Wigner + resolucion Gaussiana (mode=1).
// Usa MPI_Gatherv sin perdida de eventos y reporta eficiencia de aceptacion cinematica.
// Uso: mpirun -np <p> ./sim_core [N] [M0] [pt_min] [pt_max] [eta_min] [eta_max] [sigma] [mode] [gamma]
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <mpi.h>
#include <random>
#include <vector>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static constexpr double M_MU  = 0.1056583755;
static constexpr double M_MU2 = M_MU * M_MU;

static inline double calc_m_exact(double pt1, double eta1, double phi1,
                                  double pt2, double eta2, double phi2) {
    const double px1 = pt1 * std::cos(phi1);
    const double py1 = pt1 * std::sin(phi1);
    const double pz1 = pt1 * std::sinh(eta1);
    const double e1  = std::sqrt(px1 * px1 + py1 * py1 + pz1 * pz1 + M_MU2);

    const double px2 = pt2 * std::cos(phi2);
    const double py2 = pt2 * std::sin(phi2);
    const double pz2 = pt2 * std::sinh(eta2);
    const double e2  = std::sqrt(px2 * px2 + py2 * py2 + pz2 * pz2 + M_MU2);

    const double et = e1 + e2;
    const double px = px1 + px2;
    const double py = py1 + py2;
    const double pz = pz1 + pz2;
    const double m2 = et * et - (px * px + py * py + pz * pz);
    return (m2 > 0.0) ? std::sqrt(m2) : 0.0;
}

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);
    int rank = 0, size = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);

    int total_eventos    = 100000;
    double masa_objetivo = 91.1876;
    double pt_min        = 10.0;
    double pt_max        = 100.0;
    double eta_min       = -2.4;
    double eta_max       =  2.4;
    double sigma_masa    = 2.5;
    int modo_perfil      = 0;     // 0 = Gaussiano, 1 = Voigtiano (Breit-Wigner + Gauss)
    double gamma_bw      = 2.4952; // Ancho natural por defecto (boson Z, GeV)

    if (argc > 1) total_eventos = std::atoi(argv[1]);
    if (argc > 2) masa_objetivo = std::atof(argv[2]);
    if (argc > 3) pt_min        = std::atof(argv[3]);
    if (argc > 4) pt_max        = std::atof(argv[4]);
    if (argc > 5) eta_min       = std::atof(argv[5]);
    if (argc > 6) eta_max       = std::atof(argv[6]);
    if (argc > 7) sigma_masa    = std::atof(argv[7]);
    if (argc > 8) {
        if (std::strcmp(argv[8], "voigt") == 0 || std::strcmp(argv[8], "bw") == 0)
            modo_perfil = 1;
        else
            modo_perfil = std::atoi(argv[8]);
    }
    if (argc > 9) gamma_bw = std::atof(argv[9]);

    int base  = total_eventos / size;
    int resto = total_eventos % size;
    int eventos_por_proceso = base + (rank < resto ? 1 : 0);

    std::mt19937_64 gen(2026ULL + static_cast<unsigned long long>(rank) * 7919ULL);
    std::uniform_real_distribution<double> dist_pt(pt_min, pt_max);
    std::uniform_real_distribution<double> dist_eta(eta_min, eta_max);
    std::uniform_real_distribution<double> dist_phi(-M_PI, M_PI);
    std::uniform_int_distribution<int>     dist_signo(0, 1);
    std::normal_distribution<double>       dist_gauss(0.0, sigma_masa > 0.0 ? sigma_masa : 1.0);
    std::cauchy_distribution<double>       dist_bw(masa_objetivo, gamma_bw > 0.0 ? 0.5 * gamma_bw : 1.0);

    std::vector<double> eventos_locales;
    eventos_locales.reserve(static_cast<size_t>(eventos_por_proceso) * 8);

    int generados = 0;
    long long intentos = 0;
    const long long max_intentos = 200LL * eventos_por_proceso + 100000LL;
    const double m_min_phys = 2.0 * M_MU + 1e-4;
    const double m_window   = (modo_perfil == 1) ? std::max(10.0 * gamma_bw, 5.0 * sigma_masa + 10.0) : 1e9;

    MPI_Barrier(MPI_COMM_WORLD);
    double t_comp_start = MPI_Wtime();

    while (generados < eventos_por_proceso && intentos < max_intentos) {
        ++intentos;
        const double pt1  = dist_pt(gen);
        const double eta1 = dist_eta(gen);
        const double phi1 = dist_phi(gen);
        const double pt2  = dist_pt(gen);
        const double eta2 = dist_eta(gen);

        double masa_evento = masa_objetivo;
        if (modo_perfil == 1) {
            double m_bw = dist_bw(gen);
            if (std::abs(m_bw - masa_objetivo) > m_window) continue;
            masa_evento = m_bw + (sigma_masa > 0.0 ? dist_gauss(gen) : 0.0);
        } else if (sigma_masa > 0.0) {
            masa_evento = masa_objetivo + dist_gauss(gen);
        }
        if (masa_evento <= m_min_phys) continue;

        const double deta = eta1 - eta2;
        const double m2_ev = masa_evento * masa_evento;
        const double cos_dphi = std::cosh(deta) - m2_ev / (2.0 * pt1 * pt2);
        if (std::abs(cos_dphi) > 1.0) continue;

        double dphi = std::acos(cos_dphi);
        if (dist_signo(gen) == 0) dphi = -dphi;
        double phi2 = phi1 + dphi;
        while (phi2 >  M_PI) phi2 -= 2.0 * M_PI;
        while (phi2 < -M_PI) phi2 += 2.0 * M_PI;

        const double m_calc = calc_m_exact(pt1, eta1, phi1, pt2, eta2, phi2);

        eventos_locales.push_back(pt1);
        eventos_locales.push_back(eta1);
        eventos_locales.push_back(phi1);
        eventos_locales.push_back(pt2);
        eventos_locales.push_back(eta2);
        eventos_locales.push_back(phi2);
        eventos_locales.push_back(masa_evento);
        eventos_locales.push_back(m_calc);
        ++generados;
    }

    double t_comp_end = MPI_Wtime();

    long long intentos_global = 0;
    MPI_Reduce(&intentos, &intentos_global, 1, MPI_LONG_LONG, MPI_SUM, 0, MPI_COMM_WORLD);

    int local_count = static_cast<int>(eventos_locales.size());
    std::vector<int> counts(size, 0), displs(size, 0);
    MPI_Gather(&local_count, 1, MPI_INT, counts.data(), 1, MPI_INT, 0, MPI_COMM_WORLD);

    std::vector<double> todos_eventos;
    if (rank == 0) {
        int total_doubles = 0;
        for (int i = 0; i < size; ++i) {
            displs[i] = total_doubles;
            total_doubles += counts[i];
        }
        todos_eventos.resize(static_cast<size_t>(total_doubles));
    }

    MPI_Gatherv(eventos_locales.data(), local_count, MPI_DOUBLE,
                todos_eventos.data(), counts.data(), displs.data(), MPI_DOUBLE,
                0, MPI_COMM_WORLD);

    double t_gather_end = MPI_Wtime();

    double t_comp_local = t_comp_end - t_comp_start;
    double t_comm_local = t_gather_end - t_comp_end;
    double t_par_local  = t_gather_end - t_comp_start;

    double t_comp_max = 0.0, t_comm_max = 0.0, t_par_max = 0.0;
    MPI_Reduce(&t_comp_local, &t_comp_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_comm_local, &t_comm_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_par_local,  &t_par_max,  1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);

    if (rank == 0) {
        int n_eventos = static_cast<int>(todos_eventos.size() / 8);
        double t_io_start = MPI_Wtime();
        FILE* out = std::fopen("simulacion_eventos.csv", "w");
        if (out) {
            std::fprintf(out, "pt1,eta1,phi1,pt2,eta2,phi2,M_target,m_calc\n");
            for (int i = 0; i < n_eventos; ++i) {
                const double* r = &todos_eventos[static_cast<size_t>(i) * 8];
                std::fprintf(out, "%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f\n",
                             r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]);
            }
            std::fclose(out);
        }
        double t_io = MPI_Wtime() - t_io_start;
        double t_e2e = t_par_max + t_io;
        double acc_eff = (intentos_global > 0)
                             ? (100.0 * static_cast<double>(n_eventos) / static_cast<double>(intentos_global))
                             : 0.0;

        std::cout << std::fixed << std::setprecision(4);
        std::cout << "[+] Eventos simulados: " << n_eventos
                  << " (eficiencia aceptacion: " << acc_eff << "%)\n";
        std::cout << "[+] Masa objetivo: " << masa_objetivo
                  << " GeV  (sigma = " << sigma_masa << " GeV, modo = "
                  << (modo_perfil == 1 ? "Voigt" : "Gauss") << ")\n";
        std::cout << "[+] Intentos totales: " << intentos_global << "\n";
        std::cout << std::setprecision(6);
        std::cout << "| " << size << " \t| " << t_comp_max << " s \t| SIMULACION\n";
        std::cout << "CSV_METRICS,sim_core," << size << "," << n_eventos << ","
                  << intentos_global << "," << acc_eff << ","
                  << t_io << "," << t_comm_max << "," << t_comp_max << ","
                  << t_par_max << "," << t_e2e << "\n";
    }

    MPI_Finalize();
    return 0;
}
