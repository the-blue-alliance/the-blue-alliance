## Configuring the Development Environment

It is possible to change the way the local instance inside the dev container runs using a local configuration file. See the [[tba_dev_config.json|tba_dev_config]] documentation for more details.

## Bootstrapping Data

There are two ways to import data into a local development environment. You can either bootstrap the local db from the production site, or run the datafeeds locally to fetch data directly from FIRST.

### Bootstrapping from Prod TBA

When running locally, TBA will export a bootstrap interface at [http://localhost:8080/local/bootstrap](http://localhost:8080/local/bootstrap). You need to have an API key for the Read APIv3 on prod, which you can obtain on [your account page](https://www.thebluealliance.com/account). Then, you can choose which data you want to import by inputting its data key.

### Bootstrapping from FIRST

(TODO not implemented yet)

## Rebuilding the Development Container

If you run into issues, especially after not working with your dev instance for a while, try rebuilding and restarting your containers.

```
$ docker compose down
$ docker compose up --build
```

If you want to start completely fresh (including wiping datastore data):

```
$ docker compose down --volumes
$ docker compose up --build
```

## `web` development

If you are working on web (front-end), you should make sure to read the [[web|web]] documentation.
