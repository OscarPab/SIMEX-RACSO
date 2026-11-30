// SIMEX-RACSO: Kernel de validacion cinematica CMS Open Data (C++17 + MPI)
// Usa MPI_Scatterv (cero perdida de eventos), cache binario cern_cache.dat,
// comparacion entre formula exacta con masa del muon (m_mu = 0.1056583755 GeV)
// y aproximacion ultrarrelativista (m_mu = 0), y separacion de tiempos I/O, comm y computo.
// Uso: mpirun -np <p> ./colision_core [M_MIN] [M_MAX] [REPS]
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <mpi.h>
#include <string>
#include <vector>

static constexpr double M_MU = 0.1056583755; // Masa del muon en GeV/c^2 (PDG 2024)
static constexpr double M_MU2 = M_MU * M_MU;

static inline double calc_m_exact(double pt1, double eta1, double phi1,
                                  double pt2, double eta2, double phi2) {
    const double px1 = pt1 * std::cos(phi1);
    const double py1 = pt1 * std::sin(phi1);
    const double pz1 = pt1 * std::sinh(eta1);
    const double p1_sq = px1 * px1 + py1 * py1 + pz1 * pz1;
    const double e1 = std::sqrt(p1_sq + M_MU2);

    const double px2 = pt2 * std::cos(phi2);
    const double py2 = pt2 * std::sin(phi2);
    const double pz2 = pt2 * std::sinh(eta2);
    const double p2_sq = px2 * px2 + py2 * py2 + pz2 * pz2;
    const double e2 = std::sqrt(p2_sq + M_MU2);

    const double e_tot  = e1 + e2;
    const double px_tot = px1 + px2;
    const double py_tot = py1 + py2;
    const double pz_tot = pz1 + pz2;
    const double m2 = e_tot * e_tot - (px_tot * px_tot + py_tot * py_tot + pz_tot * pz_tot);
    return (m2 > 0.0) ? std::sqrt(m2) : 0.0;
}

static inline double calc_m_ultra(double pt1, double eta1, double phi1,
                                  double pt2, double eta2, double phi2) {
    const double m2 = 2.0 * pt1 * pt2 * (std::cosh(eta1 - eta2) - std::cos(phi1 - phi2));
    return (m2 > 0.0) ? std::sqrt(m2) : 0.0;
}

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);
    int rank = 0, size = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);

    const int NBINS = 240;
    double M_MIN = 0.0;
    double M_MAX = 120.0;
    int REPS = 1;

    if (argc > 1) M_MIN = std::atof(argv[1]);
    if (argc > 2) M_MAX = std::atof(argv[2]);
    if (argc > 3) {
        int parsed_reps = std::atoi(argv[3]);
        if (parsed_reps > 0) REPS = parsed_reps;
    }
    if (M_MIN >= M_MAX) { M_MIN = 0.0; M_MAX = 120.0; }

    std::vector<double> datos_globales;
    int eventos_totales = 0;

    MPI_Barrier(MPI_COMM_WORLD);
    double t_io_start = MPI_Wtime();

    if (rank == 0) {
        const char* archivo_binario = "cern_cache.dat";
        FILE* bin = std::fopen(archivo_binario, "rb");

        if (bin) {
            std::fseek(bin, 0, SEEK_END);
            long bytes = std::ftell(bin);
            std::rewind(bin);

            size_t total_doubles = static_cast<size_t>(bytes) / sizeof(double);
            std::vector<double> buffer_completo(total_doubles);
            size_t leidos = std::fread(buffer_completo.data(), sizeof(double), total_doubles, bin);
            std::fclose(bin);
            buffer_completo.resize(leidos);

            datos_globales.reserve(leidos);
            for (size_t i = 0; i + 6 < buffer_completo.size(); i += 7) {
                double M_filtro = buffer_completo[i + 6];
                if (M_filtro >= M_MIN && M_filtro < M_MAX) {
                    datos_globales.insert(datos_globales.end(),
                                          buffer_completo.begin() + static_cast<long>(i),
                                          buffer_completo.begin() + static_cast<long>(i + 7));
                    eventos_totales++;
                }
            }
        } else {
            FILE* csv = std::fopen("datos_cern.csv", "r");
            if (!csv) {
                std::fprintf(stderr, "[Error] No se encontro datos_cern.csv\n");
                MPI_Abort(MPI_COMM_WORLD, 1);
            }

            std::vector<double> buffer_completo;
            buffer_completo.reserve(100000 * 7);
            char linea[2048];

            if (!std::fgets(linea, sizeof(linea), csv)) {
                std::fclose(csv);
                MPI_Abort(MPI_COMM_WORLD, 1);
            }

            while (std::fgets(linea, sizeof(linea), csv)) {
                double v[21] = {0.0};
                char* ptr = linea;
                char* endptr = nullptr;
                int col = 0;

                while (col < 21 && *ptr != '\0' && *ptr != '\n' && *ptr != '\r') {
                    if (col == 2 || col == 11) {
                        while (*ptr != ',' && *ptr != '\n' && *ptr != '\r' && *ptr != '\0') ptr++;
                        if (*ptr == ',') ptr++;
                        col++;
                        continue;
                    }
                    v[col] = std::strtod(ptr, &endptr);
                    ptr = endptr;
                    while (*ptr != ',' && *ptr != '\n' && *ptr != '\r' && *ptr != '\0') ptr++;
                    if (*ptr == ',') ptr++;
                    col++;
                }

                // Formato CMS DoubleMu: pt1=7, eta1=8, phi1=9, pt2=16, eta2=17, phi2=18, M=20
                buffer_completo.push_back(v[7]);
                buffer_completo.push_back(v[8]);
                buffer_completo.push_back(v[9]);
                buffer_completo.push_back(v[16]);
                buffer_completo.push_back(v[17]);
                buffer_completo.push_back(v[18]);
                buffer_completo.push_back(v[20]);

                double M_filtro = v[20];
                if (M_filtro >= M_MIN && M_filtro < M_MAX) {
                    datos_globales.insert(datos_globales.end(),
                                          buffer_completo.end() - 7,
                                          buffer_completo.end());
                    eventos_totales++;
                }
            }
            std::fclose(csv);

            bin = std::fopen(archivo_binario, "wb");
            if (bin) {
                std::fwrite(buffer_completo.data(), sizeof(double), buffer_completo.size(), bin);
                std::fclose(bin);
                std::printf("[+] Cache binario cern_cache.dat creado (%zu eventos).\n",
                            buffer_completo.size() / 7);
            }
        }
    }

    double t_io_end = MPI_Wtime();
    double t_io = t_io_end - t_io_start;

    MPI_Barrier(MPI_COMM_WORLD);
    double t_comm_start = MPI_Wtime();

    MPI_Bcast(&eventos_totales, 1, MPI_INT, 0, MPI_COMM_WORLD);

    // Distribucion exacta con MPI_Scatterv (cero eventos perdidos)
    std::vector<int> sendcounts(size, 0), displs(size, 0);
    int base = eventos_totales / size;
    int rem  = eventos_totales % size;
    for (int r = 0; r < size; ++r) {
        int ev_r = base + (r < rem ? 1 : 0);
        sendcounts[r] = ev_r * 7;
        displs[r] = (r == 0) ? 0 : displs[r - 1] + sendcounts[r - 1];
    }

    int local_doubles = sendcounts[rank];
    std::vector<double> buffer_local(local_doubles);

    if (eventos_totales > 0) {
        MPI_Scatterv(datos_globales.data(), sendcounts.data(), displs.data(), MPI_DOUBLE,
                     buffer_local.data(), local_doubles, MPI_DOUBLE,
                     0, MPI_COMM_WORLD);
    }

    double t_comp_start = MPI_Wtime();

    std::vector<long long> hist_exact(NBINS, 0);
    std::vector<long long> hist_ultra(NBINS, 0);
    std::vector<long long> hist_cms(NBINS, 0);

    double diff_ex_sum = 0.0, diff_ex_sum2 = 0.0;
    double diff_ul_sum = 0.0, diff_ul_sum2 = 0.0;
    long long n_validos = 0;
    volatile double anti_opt = 0.0;

    for (int rep = 0; rep < REPS; ++rep) {
        bool ultima = (rep == REPS - 1);
        for (int i = 0; i < local_doubles; i += 7) {
            const double pt1   = buffer_local[i];
            const double eta1  = buffer_local[i + 1];
            const double phi1  = buffer_local[i + 2];
            const double pt2   = buffer_local[i + 3];
            const double eta2  = buffer_local[i + 4];
            const double phi2  = buffer_local[i + 5];
            const double M_cms = buffer_local[i + 6];

            const double m_ex = calc_m_exact(pt1, eta1, phi1, pt2, eta2, phi2);
            const double m_ul = calc_m_ultra(pt1, eta1, phi1, pt2, eta2, phi2);
            if (m_ex <= 0.0) continue;

            anti_opt += m_ex + m_ul;

            if (ultima) {
                if (m_ex >= M_MIN && m_ex < M_MAX) {
                    int bin = static_cast<int>((m_ex - M_MIN) / (M_MAX - M_MIN) * NBINS);
                    if (bin >= 0 && bin < NBINS) hist_exact[bin]++;
                }
                if (m_ul >= M_MIN && m_ul < M_MAX) {
                    int bin = static_cast<int>((m_ul - M_MIN) / (M_MAX - M_MIN) * NBINS);
                    if (bin >= 0 && bin < NBINS) hist_ultra[bin]++;
                }
                if (M_cms >= M_MIN && M_cms < M_MAX) {
                    int bin = static_cast<int>((M_cms - M_MIN) / (M_MAX - M_MIN) * NBINS);
                    if (bin >= 0 && bin < NBINS) hist_cms[bin]++;
                }

                double d_ex = m_ex - M_cms;
                double d_ul = m_ul - M_cms;
                diff_ex_sum  += d_ex;
                diff_ex_sum2 += d_ex * d_ex;
                diff_ul_sum  += d_ul;
                diff_ul_sum2 += d_ul * d_ul;
                n_validos++;
            }
        }
    }

    double t_comp_end = MPI_Wtime();

    std::vector<long long> hist_exact_g(NBINS, 0);
    std::vector<long long> hist_ultra_g(NBINS, 0);
    std::vector<long long> hist_cms_g(NBINS, 0);
    MPI_Reduce(hist_exact.data(), hist_exact_g.data(), NBINS, MPI_LONG_LONG, MPI_SUM, 0, MPI_COMM_WORLD);
    MPI_Reduce(hist_ultra.data(), hist_ultra_g.data(), NBINS, MPI_LONG_LONG, MPI_SUM, 0, MPI_COMM_WORLD);
    MPI_Reduce(hist_cms.data(),   hist_cms_g.data(),   NBINS, MPI_LONG_LONG, MPI_SUM, 0, MPI_COMM_WORLD);

    double stats_local[5]  = {diff_ex_sum, diff_ex_sum2, diff_ul_sum, diff_ul_sum2, static_cast<double>(n_validos)};
    double stats_global[5] = {0.0, 0.0, 0.0, 0.0, 0.0};
    MPI_Reduce(stats_local, stats_global, 5, MPI_DOUBLE, MPI_SUM, 0, MPI_COMM_WORLD);

    double t_reduce_end = MPI_Wtime();

    double t_comm_local = (t_comp_start - t_comm_start) + (t_reduce_end - t_comp_end);
    double t_comp_local = t_comp_end - t_comp_start;
    double t_par_local  = t_reduce_end - t_comm_start;

    double t_comm_max = 0.0, t_comp_max = 0.0, t_par_max = 0.0;
    MPI_Reduce(&t_comm_local, &t_comm_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_comp_local, &t_comp_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_par_local,  &t_par_max,  1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);

    if (rank == 0) {
        double n_g = stats_global[4];
        double mu_ex = 0.0, sig_ex = 0.0, mu_ul = 0.0, sig_ul = 0.0;
        if (n_g > 0.0) {
            mu_ex = stats_global[0] / n_g;
            double v_ex = stats_global[1] / n_g - mu_ex * mu_ex;
            sig_ex = std::sqrt(v_ex > 0.0 ? v_ex : 0.0);

            mu_ul = stats_global[2] / n_g;
            double v_ul = stats_global[3] / n_g - mu_ul * mu_ul;
            sig_ul = std::sqrt(v_ul > 0.0 ? v_ul : 0.0);
        }

        double t_e2e = t_io + t_par_max;

        std::cout << "[+] Rango de masa: [" << M_MIN << ", " << M_MAX << ") GeV\n";
        std::cout << "[+] Eventos procesados: " << static_cast<long long>(n_g)
                  << " (x" << REPS << " reps, cero perdidos)\n";
        std::cout << std::scientific << std::setprecision(4);
        std::cout << "[+] Formula exacta (m_mu):    Delta media = " << mu_ex
                  << " GeV, sigma = " << sig_ex << " GeV\n";
        std::cout << "[+] Aprox. ultrarrelativista: Delta media = " << mu_ul
                  << " GeV, sigma = " << sig_ul << " GeV\n";
        std::cout << std::fixed << std::setprecision(6);
        std::cout << "[+] Tiempos -> I/O: " << t_io << " s | Comm MPI: " << t_comm_max
                  << " s | Computo: " << t_comp_max << " s | Total E2E: " << t_e2e << " s\n";
        std::cout << "| " << size << " \t| " << t_par_max << " s \t| CERN_RECALC\n";
        std::cout << "CSV_METRICS,colision_core," << size << "," << static_cast<long long>(n_g)
                  << "," << REPS << "," << t_io << "," << t_comm_max << ","
                  << t_comp_max << "," << t_par_max << "," << t_e2e << ","
                  << std::scientific << std::setprecision(6)
                  << mu_ex << "," << sig_ex << "," << mu_ul << "," << sig_ul << "\n";

        // Compatible con ClusterApp.py (3 columnas: masa_GeV,recalculado,cms)
        std::ofstream out("histograma_colision.csv");
        out << "masa_GeV,recalculado,cms\n";
        for (int b = 0; b < NBINS; ++b) {
            double m_bin = M_MIN + (b + 0.5) * (M_MAX - M_MIN) / NBINS;
            out << std::fixed << std::setprecision(6) << m_bin << ","
                << hist_exact_g[b] << "," << hist_cms_g[b] << "\n";
        }
        out.close();

        // Archivo extendido con ambos histogramas para analisis cientifico
        std::ofstream out2("histograma_colision_comparacion.csv");
        out2 << "masa_GeV,recalc_exacto,recalc_ultra,cms\n";
        for (int b = 0; b < NBINS; ++b) {
            double m_bin = M_MIN + (b + 0.5) * (M_MAX - M_MIN) / NBINS;
            out2 << std::fixed << std::setprecision(6) << m_bin << ","
                 << hist_exact_g[b] << "," << hist_ultra_g[b] << "," << hist_cms_g[b] << "\n";
        }
        out2.close();

        std::ofstream st("estadisticas_colision.csv");
        st << "eventos,diff_media,diff_sigma,tiempo_s,m_min,m_max,diff_ultra_media,diff_ultra_sigma,t_io,t_comm,t_comp\n";
        st << static_cast<long long>(n_g) << ","
           << std::scientific << std::setprecision(6) << mu_ex << "," << sig_ex << ","
           << std::fixed << std::setprecision(6) << t_par_max << ","
           << M_MIN << "," << M_MAX << ","
           << std::scientific << std::setprecision(6) << mu_ul << "," << sig_ul << ","
           << std::fixed << std::setprecision(6) << t_io << "," << t_comm_max << "," << t_comp_max << "\n";
        st.close();
    }

    MPI_Finalize();
    return 0;
}
