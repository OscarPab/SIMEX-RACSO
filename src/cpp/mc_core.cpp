// SIMEX-RACSO: Kernel Monte Carlo puro (C++17 + MPI)
// Estima I = integral_0^pi sin(x) dx = 2 mediante muestreo uniforme paralelo.
// Uso: mpirun -np <p> ./mc_core [N_total]
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <mpi.h>
#include <random>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

int main(int argc, char** argv) {
    MPI_Init(&argc, &argv);
    int rank = 0, size = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &size);

    long long n_total = 50000000LL;
    if (argc > 1) {
        long long parsed = std::atoll(argv[1]);
        if (parsed > 0) n_total = parsed;
    }

    // Distribucion exacta sin perdida de muestras
    long long base = n_total / size;
    long long rem  = n_total % size;
    long long n_local = base + (rank < rem ? 1 : 0);

    std::mt19937_64 gen(2026ULL + static_cast<unsigned long long>(rank) * 1000003ULL);
    std::uniform_real_distribution<double> dist(0.0, M_PI);

    MPI_Barrier(MPI_COMM_WORLD);
    double t0 = MPI_Wtime();

    double sum_local = 0.0;
    double sum2_local = 0.0;
    for (long long i = 0; i < n_local; ++i) {
        double y = std::sin(dist(gen));
        sum_local += y;
        sum2_local += y * y;
    }

    double t1 = MPI_Wtime();

    double sum_global = 0.0;
    double sum2_global = 0.0;
    MPI_Reduce(&sum_local, &sum_global, 1, MPI_DOUBLE, MPI_SUM, 0, MPI_COMM_WORLD);
    MPI_Reduce(&sum2_local, &sum2_global, 1, MPI_DOUBLE, MPI_SUM, 0, MPI_COMM_WORLD);

    double t2 = MPI_Wtime();

    double t_comp_local = t1 - t0;
    double t_comm_local = t2 - t1;
    double t_tot_local  = t2 - t0;

    double t_comp_max = 0.0, t_comm_max = 0.0, t_tot_max = 0.0;
    MPI_Reduce(&t_comp_local, &t_comp_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_comm_local, &t_comm_max, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
    MPI_Reduce(&t_tot_local,  &t_tot_max,  1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);

    if (rank == 0) {
        double mean_y = sum_global / static_cast<double>(n_total);
        double var_y  = sum2_global / static_cast<double>(n_total) - mean_y * mean_y;
        if (var_y < 0.0) var_y = 0.0;
        double integral_est = M_PI * mean_y;
        double sigma_est    = M_PI * std::sqrt(var_y / static_cast<double>(n_total));
        double abs_err      = std::abs(integral_est - 2.0);

        std::cout << std::fixed << std::setprecision(8);
        std::cout << "[+] Muestras N=" << n_total
                  << " | Integral=" << integral_est
                  << " +/- " << sigma_est
                  << " (err=" << abs_err << ")\n";
        std::cout << std::setprecision(6);
        std::cout << "| " << size << " \t| " << t_tot_max << " s \t| MONTE_CARLO\n";
        std::cout << "CSV_METRICS,mc_core," << size << "," << n_total << ","
                  << t_comp_max << "," << t_comm_max << "," << t_tot_max << ","
                  << std::setprecision(10) << integral_est << "," << sigma_est << "," << abs_err << "\n";
    }

    MPI_Finalize();
    return 0;
}
