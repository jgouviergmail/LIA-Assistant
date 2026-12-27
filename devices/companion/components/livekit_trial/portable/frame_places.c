/* Which place of a frame each input of the converter is (livekit_trial/frame_places.h). */
#include "livekit_trial/frame_places.h"

#include <float.h>
#include <math.h>

/* The place that rose most with an input, when it is that input's alone: it rose by the least
 * asked, and no other place by half as much. `rise_db` gets the most any place rose. */
static int place_of(const float floor_db[FRAME_PLACES], const float raised_db[FRAME_PLACES],
                    float least_db, float *rise_db)
{
    int most = FRAME_NO_PLACE;
    float most_db = 0.0f;
    float next_db = -FLT_MAX; /* the most another place rose */
    for (int place = 0; place < FRAME_PLACES; place++) {
        const float rise = raised_db[place] - floor_db[place];
        if (isnan(rise)) {
            continue; /* a level that is no number is no rise */
        }
        if (most == FRAME_NO_PLACE || rise > most_db) {
            next_db = most == FRAME_NO_PLACE ? next_db : most_db;
            most = place;
            most_db = rise;
        } else if (rise > next_db) {
            next_db = rise;
        }
    }
    *rise_db = most_db;
    const bool its_own = most != FRAME_NO_PLACE && most_db >= least_db && next_db < 0.5f * most_db;
    return its_own ? most : FRAME_NO_PLACE;
}

bool frame_places_find(const float floor_db[FRAME_PLACES],
                       const float raised_db[FRAME_INPUTS][FRAME_PLACES], float least_db,
                       frame_places_t *out)
{
    for (int input = 0; input < FRAME_INPUTS; input++) {
        out->place[input] = FRAME_NO_PLACE;
        out->rise_db[input] = 0.0f;
    }
    if (!(least_db > 0.0f)) {
        return false;
    }
    int claimed[FRAME_INPUTS];
    for (int input = 0; input < FRAME_INPUTS; input++) {
        claimed[input] = place_of(floor_db, raised_db[input], least_db, &out->rise_db[input]);
    }
    /* A place two inputs claim is neither's: one of them is read wrong, and nothing says which. */
    bool all = true;
    for (int input = 0; input < FRAME_INPUTS; input++) {
        bool alone = claimed[input] != FRAME_NO_PLACE;
        for (int other = 0; alone && other < FRAME_INPUTS; other++) {
            alone = other == input || claimed[other] != claimed[input];
        }
        out->place[input] = alone ? claimed[input] : FRAME_NO_PLACE;
        all = all && alone;
    }
    return all;
}

int frame_place_of_the_same_word(int place)
{
    return place >= 0 && place < FRAME_PLACES ? (place ^ 1) : FRAME_NO_PLACE;
}
