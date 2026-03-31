#include "allocator.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

/* ========================================================================= 
 * Утиліти та контроль цілісності
 * ========================================================================= */

/* Допоміжна функція для візуалізації заголовку секції */
static void print_header(const char *name) {
    printf("\n================================================================\n");
    printf(" TEST CASE: %s\n", name);
    printf("================================================================\n");
}

static uint32_t compute_checksum(const void *data, size_t len) {
    uint32_t sum = 0;
    const uint8_t *p = (const uint8_t *)data;
    for (size_t i = 0; i < len; i++)
        sum = sum * 31 + p[i];
    return sum;
}

#define MAX_ALLOCS 8192

typedef struct {
    void    *ptr;
    size_t   size;
    uint32_t checksum;
} alloc_record_t;

static alloc_record_t records[MAX_ALLOCS];
static int num_records = 0;

static void fill_block(alloc_record_t *r) {
    uint8_t *p = (uint8_t *)r->ptr;
    for (size_t i = 0; i < r->size; i++)
        p[i] = (uint8_t)((i * 7 + 13) ^ (r->size & 0xFF));
    r->checksum = compute_checksum(r->ptr, r->size);
}

static int verify_block(alloc_record_t *r) {
    if (compute_checksum(r->ptr, r->size) == r->checksum) return 1;
    printf("\n[FAIL] Checksum mismatch at %p (size %zu)\n", r->ptr, r->size);
    return 0;
}

static uint32_t rng_state = 12345;
static uint32_t my_rand() {
    rng_state = rng_state * 1103515245 + 12345;
    return (rng_state >> 16) & 0x7FFF;
}

static void print_section(const char *name) {
    printf("\n--- %s ---\n", name);
}

/* 1. Тест на злиття блоків (Coalescing) */
static void test_coalescing(void) {
    print_header("Coalescing & Fragmentation Control");

    void *p1 = mem_alloc(1024);
    void *p2 = mem_alloc(1024);
    void *p3 = mem_alloc(1024);
    
    printf("Allocated three 1KB blocks: %p, %p, %p\n", p1, p2, p3);
    mem_show();

    printf("\nFreeing middle block (p2)...\n");
    mem_free(p2);
    mem_show(); // Має бути один FREE блок між p1 та p3

    printf("\nFreeing first block (p1)...\n");
    mem_free(p1);
    mem_show(); // p1 та p2 повинні злитися в один FREE блок ~2KB

    printf("\nFreeing last block (p3)...\n");
    mem_free(p3);
    mem_show(); // Вся арена повинна стати одним великим FREE блоком (або видалитися, якщо арена порожня)
}

/* 2. Тест на стратегію Best-Fit (AVL Tree) */
static void test_best_fit(void) {
    print_header("Best-Fit Strategy (AVL Tree Search)");

    // Створюємо "дірки" різного розміру
    void *p1 = mem_alloc(512);   // Hole A
    void *gap1 = mem_alloc(128); 
    void *p2 = mem_alloc(2048);  // Hole B
    void *gap2 = mem_alloc(128);
    void *p3 = mem_alloc(1024);  // Hole C
    void *gap3 = mem_alloc(128);

    mem_free(p1);
    mem_free(p2);
    mem_free(p3);

    printf("Created holes: 512B, 2048B, 1024B. Requesting 800B...\n");
    // Алокатор повинен обрати дірку 1024B (найближчий більший), а не 2048B (first-fit міг би взяти її)
    void *best = mem_alloc(800);
    printf("Allocated 800B at: %p\n", best);
    
    mem_show(); // Перевірте, чи блок 800B знаходиться там, де був p3 (1024B)

    mem_free(best);
    mem_free(gap1); mem_free(gap2); mem_free(gap3);
}

/* 3. Тест на Realloc (In-place growth vs Moving) */
static void test_realloc_smart(void) {
    print_header("Smart Realloc (Successor Absorption)");

    void *p1 = mem_alloc(512);
    void *p2 = mem_alloc(512); // Цей блок ми звільнимо, щоб p1 міг розширитися на його місце
    void *p3 = mem_alloc(512);

    mem_free(p2);
    printf("p1=%p, p2 (freed), p3=%p. Growing p1 from 512 to 800...\n", p1, p3);

    void *new_p1 = mem_realloc(p1, 800);
    if (new_p1 == p1) {
        printf("PASS: Realloc expanded in-place by absorbing successor.\n");
    } else {
        printf("FAIL: Realloc moved memory unnecessarily.\n");
    }

    printf("\nShrinking p1 back to 128...\n");
    new_p1 = mem_realloc(new_p1, 128);
    mem_show(); // Має з'явитися новий FREE блок після p1

    mem_free(new_p1);
    mem_free(p3);
}

/* 4. Тест на переповнення арени (Multi-Arena) */
static void test_multi_arena(void) {
    print_header("Multi-Arena Support");

    size_t big_size = 200 * 1024; // Близько до ліміту default_arena_size (256KB)
    printf("Allocating first big block (200KB)...\n");
    void *a1 = mem_alloc(big_size);
    
    printf("Allocating second big block (200KB) - should trigger new arena...\n");
    void *a2 = mem_alloc(big_size);

    mem_show(); // Маємо побачити 2 арени в списку

    mem_free(a1);
    mem_free(a2);
}

/* ========================================================================= 
 * Сценарій 3: Автоматичний стрес-тест (100k операцій)
 * ========================================================================= */

static void test_stress(int iterations) {
    print_section("TEST: Stress Test & Data Integrity");
    num_records = 0;
    int errors = 0;

    for (int i = 0; i < iterations; i++) {
        int op = my_rand() % 100;

        if (op < 40 && num_records < MAX_ALLOCS) {
            size_t sz = (my_rand() % 4096) + 1;
            void *ptr = mem_alloc(sz);
            if (ptr) {
                records[num_records].ptr = ptr;
                records[num_records].size = sz;
                fill_block(&records[num_records]);
                num_records++;
            }
        } 
        else if (op < 70 && num_records > 0) {
            int idx = my_rand() % num_records;
            if (!verify_block(&records[idx])) errors++;
            mem_free(records[idx].ptr);
            records[idx] = records[--num_records];
        } 
        else if (num_records > 0) {
            int idx = my_rand() % num_records;
            if (!verify_block(&records[idx])) errors++;
            size_t new_sz = (my_rand() % 8192) + 1;
            void *new_ptr = mem_realloc(records[idx].ptr, new_sz);
            if (new_ptr) {
                records[idx].ptr = new_ptr;
                records[idx].size = new_sz;
                fill_block(&records[idx]);
            }
        }
        if (i > 0 && i % 25000 == 0) printf("  Processed %d operations...\n", i);
    }

    printf("Finalizing: checking and freeing %d blocks...\n", num_records);
    for (int i = 0; i < num_records; i++) {
        if (!verify_block(&records[i])) errors++;
        mem_free(records[i].ptr);
    }
    
    printf("STRESS TEST RESULT: %s (%d errors)\n", errors == 0 ? "PASS" : "FAIL", errors);
}

/* ========================================================================= 
 * Головна функція
 * ========================================================================= */

int main(void) {
    // Ініціалізація алокатора: 512KB арена, 4KB сторінка
    mem_init(512 * 1024, 4096);

    test_coalescing();
    test_best_fit();
    test_realloc_smart();
    test_multi_arena();
    test_stress(200000);

    printf("\n--- ALL TESTS COMPLETED ---\n");
    mem_show();

    return 0;
}