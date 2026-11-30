// SIMEX-RACSO: Kernel de precomputacion de eventos 3D (C++17 + MPI)
// Reutiliza cache binario cern_cache.dat, usa MPI_Scatterv/MPI_Gatherv sin perdida
// de eventos y formula exacta con masa del muon (m_mu = 0.1056583755 GeV).
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <mpi.h>
#include <vector>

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
            datos_globales.resize(total_doubles);
            size_t leidos = std::fread(datos_globales.data(), sizeof(double), total_doubles, bin);
            std::fclose(bin);
            datos_globales.resize(leidos);
            eventos_totales = static_cast<int>(leidos / 7);
        } else {
            FILE* csv = std::fopen("datos_cern.csv", "r");
            if (!csv) {
                std::fprintf(stderr, "[Error] No se encontro datos_cern.csv\n");
                MPI_Abort(MPI_COMM_WORLD, 1);
            }
            datos_globales.reserve(100000 * 7);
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
                datos_globales.push_back(v[7]);
                datos_globales.push_back(v[8]);
                datos_globales.push_back(v[9]);
                datos_globales.push_back(v[16]);
                datos_globales.push_back(v[17]);
                datos_globales.push_back(v[18]);
                datos_globales.push_back(v[20]);
                eventos_totales++;
            }
            std::fclose(csv);

            bin = std::fopen(archivo_binario, "wb");
            if (bin) {
                std::fwrite(datos_globales.data(), sizeof(double), datos_globales.size(), bin);
                std::fclose(bin);
            }
        }
    }

    double t_io_read = MPI_Wtime() - t_io_start;

    MPI_Barrier(MPI_COMM_WORLD);
    double t_comm_start = MPI_Wtime();

    MPI_Bcast(&eventos_totales, 1, MPI_INT, 0, MPI_COMM_WORLD);

    std::vector<int> sendcounts(size, 0), sdispls(size, 0);
    std::vector<int> recvcounts(size, 0), rdispls(size, 0);
    int base = eventos_totales / size;
    int rem  = eventos_totales % size;
    for (int r = 0; r < size; ++r) {
        int ev_r = base + (r < rem ? 1 : 0);
        sendcounts[r] = ev_r * 7;
        recvcounts[r] = ev_r * 8;
        sdispls[r] = (r == 0) ? 0 : sdispls[r - 1] + sendcounts[r - 1];
        rdispls[r] = (r == 0) ? 0 : rdispls[r - 1] + recvcounts[r - 1];
    }

    int ev_local = base + (rank < rem ? 1 : 0);
    std::vector<double> buffer_local(ev_local * 7);
    std::vector<double> resultado_local(ev_local * 8);

    if (eventos_totales > 0) {
        MPI_Scatterv(datos_globales.data(), sendcounts.data(), sdispls.data(), MPI_DOUBLE,
                     buffer_local.data(), ev_local * 7, MPI_DOUBLE,
                     0, MPI_COMM_WORLD);
    }

    double t_comp_start = MPI_Wtime();

    for (int j = 0; j < ev_local; ++j) {
        const int i = j * 7;
        const double pt1   = buffer_local[i];
        const double eta1  = buffer_local[i + 1];
        const double phi1  = buffer_local[i + 2];
        const double pt2   = buffer_local[i + 3];
        const double eta2  = buffer_local[i + 4];
        const double phi2  = buffer_local[i + 5];
        const double M_cms = buffer_local[i + 6];

        const double m_recalc = calc_m_exact(pt1, eta1, phi1, pt2, eta2, phi2);

        resultado_local[j * 8 + 0] = pt1;
        resultado_local[j * 8 + 1] = eta1;
        resultado_local[j * 8 + 2] = phi1;
        resultado_local[j * 8 + 3] = pt2;
        resultado_local[j * 8 + 4] = eta2;
        resultado_local[j * 8 + 5] = phi2;
        resultado_local[j * 8 + 6] = M_cms;
        resultado_local[j * 8 + 7] = m_recalc;
    }

    double t_comp_end = MPI_Wtime();

    std::vector<double> resultado_global;
    if (rank == 0) resultado_global.resize(static_cast<size_t>(eventos_totales) * 8);

    if (eventos_totales > 0) {
        MPI_Gatherv(resultado_local.data(), ev_local * 8, MPI_DOUBLE,
                    resultado_global.data(), recvcounts.data(), rdispls.data(), MPI_DOUBLE,
                    0, MPI_COMM_WORLD);
    }

    double t_gather_end = MPI_Wtime();

    double t_comm_local = (t_comp_start - t_comm_start) + (t_gather_end - t_comp_end);
    double t_comp_local = t_comp_end - t_comp_start;
    double t_par_local  = t_gather_end - t_comm_start;

    double t_comm_max = 0.0, t_comp_max = 0.0, t_par_max = 0.0;
    MPI_Reduce(&t_comm_local, &t_comm_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_comp_local, &t_comp_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_par_local,  &t_par_max,  1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);

    if (rank == 0) {
        double t_write_start = MPI_Wtime();
        FILE* out = std::fopen("animacion_eventos.csv", "w");
        if (out) {
            std::fprintf(out, "pt1,eta1,phi1,pt2,eta2,phi2,M_cms,m_recalc\n");
            for (int j = 0; j < eventos_totales; ++j) {
                const double* r = &resultado_global[static_cast<size_t>(j) * 8];
                std::fprintf(out, "%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f\n",
                             r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]);
            }
            std::fclose(out);
        }
        double t_io_write = MPI_Wtime() - t_write_start;
        double t_io_total = t_io_read + t_io_write;
        double t_e2e = t_io_total + t_par_max;

        std::cout << std::fixed << std::setprecision(6);
        std::cout << "[+] Eventos precomputados: " << eventos_totales << " (cero perdidos)\n";
        std::cout << "| " << size << " \t| " << t_par_max << " s \t| ANIMACION\n";
        std::cout << "CSV_METRICS,anim_core," << size << "," << eventos_totales << ","
                  << t_io_total << "," << t_comm_max << "," << t_comp_max << ","
                  << t_par_max << "," << t_e2e << "\n";
    }

    MPI_Finalize();
    return 0;
}
